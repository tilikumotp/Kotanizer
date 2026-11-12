"""Automatic topic clustering across small and large document collections."""

from __future__ import annotations

from collections import Counter
import math
import os
from pathlib import Path
import re
import unicodedata

import numpy as np
from loguru import logger
from sklearn.cluster import AgglomerativeClustering
from sklearn.metrics import silhouette_score

from app.intelligence.text_utils import TURKISH_STOP_WORDS, WORD_RE, ascii_fold, center_normalize, nominal_lemma, tr_casefold, tr_lower
from app.models.ast_schema import DocumentAST
from app.parsers.base_parser import clean_title

NAMING_STOP_WORDS = TURKISH_STOP_WORDS | {
    "bolum", "ders", "hafta", "konu", "lecture", "modul", "module", "not", "notlari", "notu",
    "ozet", "part", "section", "slayt", "slide", "sunum", "unit", "unite", "week",
    "giris", "temel", "genel", "ornek", "uygulama", "kavram", "yontem", "model", "veri", "analiz",
    "sistem", "islem", "deger", "sonuc", "kullan", "kullanim", "üzerine", "uzerine", "hakkinda",
    "verilen", "ilgili", "olarak", "gore", "kadar", "sonra", "once", "arasinda", "icinde",
    "removed", "copy", "kopya", "final", "draft", "yeni", "eski",
    "devam", "devami", "ek", "vize", "hazirlik", "calisma", "calismasi",
    # scanned-course PDF metadata boilerplate (university / open-education covers)
    "universite", "universitesi", "acikogretim", "yuksekokul", "fakulte", "enstitu",
    "akademi", "university", "faculty", "institute", "college", "ogretim", "uzaktan",
}
MIN_CLUSTER_SIZE = 2
# Existing-folder mode (tuned on real course folders, see tests):
MOVE_MARGIN = 0.40      # a doc leaves its own folder only if another folder is this much closer
ASSIGN_MIN_SIM = 0.25   # a loose doc joins an existing folder only above this similarity
MIN_TARGET_SIZE = 3     # a folder needs this many documents to attract misfiled ones
MIN_PREFIX_GROUP = 3    # a filename series needs this many members to form its own folder
_ILLEGAL_NAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_CAMEL_RE = re.compile(r"([a-zçğıöşü])([A-ZÇĞİÖŞÜ])")
_PHRASE_SKIP = frozenset({
    "hafta", "week", "ders", "unite", "unitesi", "unit", "chapter", "lecture", "bolum", "bolumu",
    "not", "notu", "notlari", "notlar", "slayt", "slide", "sunum", "ozet", "final", "tekrar",
    "kopya", "copy", "removed", "pdf", "docx", "pptx", "ornek", "yedek", "draft", "odev", "sinav",
    "devam", "devami", "ek", "vize", "hazirlik", "calisma", "calismasi", "giris", "cikmis",
})
_INSTITUTION_WORDS = frozenset({
    "universite", "universitesi", "acikogretim", "yuksekokul", "fakulte", "enstitu", "akademi",
    "university", "faculty", "institute", "college", "ogretim", "uzaktan",
})
_FUNCTION_WORDS = frozenset({"ve", "veya", "ile", "icin", "ama", "veya"})


def _objective_word(word: str) -> bool:
    """Learning-objective verbal nouns ('açıklayabilme') that course-book title pages leak into metadata."""
    folded = ascii_fold(tr_lower(word))
    return len(folded) > 6 and folded.endswith(("bilme", "bilmek", "abilir", "ebilir"))


def _display_case(text: str) -> str:
    """'isletme ilkeleri' -> 'İşletme İlkeleri'; keeps 'BT' and lower-case 've' as they are."""
    out: list[str] = []
    for index, word in enumerate(text.split()):
        if len(word) > 1 and word == word.upper():
            out.append(word)
        elif index and ascii_fold(tr_lower(word)) in _FUNCTION_WORDS:
            out.append(tr_lower(word))
        else:
            out.append(_title_word(word))
    return " ".join(out)


def _series_key(stem: str) -> tuple[tuple[str, ...], list[str]] | None:
    """(key, display_words) from a filename stem: leading words before the first series marker.

    'isletme ilkeleri 3.Ünite' -> (('isletme', 'ilkeleri'), ['isletme', 'ilkeleri']);
    stopwords stay in display ('Genel Muhasebe') but not in the matching key ('muhasebe').
    """
    spaced = _CAMEL_RE.sub(r"\1 \2", stem.replace("_", " ").replace("-", " "))
    matches = WORD_RE.findall(spaced)
    if not matches:
        return None
    key: list[str] = []
    display: list[str] = []
    for word in matches:
        folded = ascii_fold(tr_lower(word))
        if folded in _PHRASE_SKIP or folded in _INSTITUTION_WORDS:
            break
        if len(folded) < 2:
            continue
        display.append(word)
        if folded not in NAMING_STOP_WORDS:
            key.append(folded)
    if not key:
        return None
    return tuple(key), display


def readable_folder_name(text: str, limit: int = 60) -> str:
    """Human-friendly folder name: keeps Turkish letters and spaces, strips only Windows-illegal characters."""
    cleaned = _ILLEGAL_NAME_CHARS.sub(" ", text).replace("_", " ")
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .-")
    return cleaned[:limit].strip(" .-") or "Genel Konu"


def _safe_folder_name(text: str, ascii_only: bool = True) -> str:
    if not ascii_only:
        return readable_folder_name(text)
    folded = unicodedata.normalize("NFKD", ascii_fold(text)).encode("ascii", "ignore").decode("ascii")
    cleaned = re.sub(r"[^\w\s-]", "", folded).strip()
    cleaned = re.sub(r"[\s_-]+", "_", cleaned)
    return cleaned[:48].strip("_") or "Genel_Konu"


def _title_word(word: str) -> str:
    lowered = tr_lower(word)
    return ("İ" if lowered[:1] == "i" else lowered[:1].upper()) + lowered[1:]


def _tidy_case(text: str) -> str:
    return " ".join(_title_word(word) for word in text.split()) if text == text.upper() else text


def _unit(vector: np.ndarray) -> np.ndarray:
    return vector / max(float(np.linalg.norm(vector)), 1e-12)


def _clip(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, float(value)))


def _folder_key(path: str) -> str:
    return os.path.normcase(os.path.normpath(path))


def _folder_matches_docs(folder_name: str, group: list[DocumentAST]) -> bool:
    spaced = _CAMEL_RE.sub(r"\1 \2", folder_name.replace("_", " ").replace("-", " "))
    tokens = [ascii_fold(tr_lower(w)) for w in WORD_RE.findall(spaced) if len(w) >= 2]
    if not tokens:
        return False
    blob = ascii_fold(
        tr_lower(" ".join(f"{Path(d.file_path).stem} {d.title} {d.full_text[:1000]}" for d in group))
    )
    return any(t[:4] in blob for t in tokens)


class Clusterer:
    def cluster(
        self,
        documents: list[DocumentAST],
        embeddings: np.ndarray,
        root: Path | str | None = None,
        respect_existing: bool = True,
    ) -> list[dict]:
        if not documents:
            return []
        centered = center_normalize(np.asarray(embeddings, dtype=np.float64))
        if respect_existing and root is not None:
            seeded = self._cluster_seeded(documents, embeddings, centered, str(root))
            if seeded is not None:
                return seeded
        results = self._cluster_free(documents, embeddings)
        self._decorate(results, documents, centered)
        for item in results:
            item.pop("series", None)
        return results

    def _cluster_free(self, documents: list[DocumentAST], embeddings: np.ndarray) -> list[dict]:
        if len(documents) >= 350:
            labels = self._pca_hdbscan(embeddings)
            labels = self._absorb_tiny_clusters(labels)
            groups: dict[int, list[DocumentAST]] = {}
            for document, label in zip(documents, labels.tolist()):
                groups.setdefault(int(label), []).append(document)
            names = self._name_clusters(groups)
            results = []
            for cluster_id, items in sorted(groups.items(), key=lambda item: (item[0] == -1, item[0])):
                results.append(
                    {
                        "cluster_id": len(results),
                        "folder_name": names[cluster_id],
                        "document_paths": [item.file_path for item in items],
                    }
                )
            logger.info("Clustered {} documents into {} groups", len(documents), len(results))
            return results

        results: list[dict] = []
        used: set[str] = set()
        series_groups, rest = self._prefix_series_groups(documents)
        for members in series_groups:
            entries = [_series_key(Path(documents[index].file_path).stem) for index in members]
            base = self._display_from(
                [entry[1] for entry in entries],
                depth=min(len(entry[1]) for entry in entries),
            )
            name, suffix = base, 2
            while name.casefold() in used:
                name = f"{base} {suffix}"
                suffix += 1
            used.add(name.casefold())
            results.append(
                {
                    "cluster_id": len(results),
                    "folder_name": name,
                    "document_paths": [documents[index].file_path for index in members],
                    "series": True,
                }
            )
        if rest:
            labels = self._hierarchical_auto(embeddings[rest])
            labels = self._absorb_tiny_clusters(labels)
            rest_documents = [documents[index] for index in rest]
            groups = {}
            for document, label in zip(rest_documents, labels.tolist()):
                groups.setdefault(int(label), []).append(document)
            names = self._name_clusters(groups)
            for cluster_id, items in sorted(groups.items(), key=lambda item: (item[0] == -1, item[0])):
                base, name, suffix = names[cluster_id], names[cluster_id], 2
                while name.casefold() in used:
                    name = f"{base} {suffix}"
                    suffix += 1
                used.add(name.casefold())
                results.append(
                    {
                        "cluster_id": len(results),
                        "folder_name": name,
                        "document_paths": [item.file_path for item in items],
                    }
                )
        logger.info("Clustered {} documents into {} groups", len(documents), len(results))
        return results

    def _cluster_seeded(
        self, documents: list[DocumentAST], embeddings: np.ndarray, centered: np.ndarray, root: str
    ) -> list[dict] | None:
        """Existing sub-folders are the user's own labels: keep coherent leaf folders, place loose files and flag outliers."""
        root_key = _folder_key(root)
        all_dirs = {_folder_key(os.path.dirname(d.file_path)) for d in documents}
        container_dirs = {
            d for d in all_dirs
            if d == root_key or any(other.startswith(d + os.sep) for other in all_dirs if other != d)
        }
        folders: dict[str, dict] = {}
        loose: list[int] = []
        for index, document in enumerate(documents):
            parent = os.path.dirname(document.file_path)
            key = _folder_key(parent)
            if key in container_dirs:
                loose.append(index)
            else:
                folders.setdefault(key, {"path": parent, "members": []})["members"].append(index)
        for key in list(folders):
            members = folders[key]["members"]
            if len(members) >= 4:
                cent = _unit(centered[members].mean(axis=0))
                if float((centered[members] @ cent).mean()) < 0.35:
                    loose.extend(members)
                    del folders[key]
        if not folders:
            return None
        centroids = {key: _unit(centered[info["members"]].mean(axis=0)) for key, info in folders.items()}
        assigned: dict[str, list[int]] = {key: [] for key in folders}
        confidence: dict[int, float] = {}
        reasons: dict[int, str] = {}

        for key, info in folders.items():
            members = info["members"]
            name = os.path.basename(info["path"])
            targets = [other for other in folders if other != key and len(folders[other]["members"]) >= MIN_TARGET_SIZE]
            for index in members:
                own = (
                    float(centered[index] @ _unit(centered[[m for m in members if m != index]].mean(axis=0)))
                    if len(members) > 1 else None
                )
                best_key, best_sim = None, -1.0
                for other in targets:
                    sim = float(centered[index] @ centroids[other])
                    if sim > best_sim:
                        best_key, best_sim = other, sim
                if own is not None and best_key is not None and best_sim - own > MOVE_MARGIN and best_sim >= 0.5:
                    margin = best_sim - own
                    assigned[best_key].append(index)
                    confidence[index] = _clip(0.3 + margin, 0.3, 0.7)
                    reasons[index] = (
                        f"İçeriği '{os.path.basename(folders[best_key]['path'])}' klasörüne, "
                        f"bulunduğu '{name}' klasöründen daha çok benziyor."
                    )
                    continue
                assigned[key].append(index)
                if own is None or best_key is None or own >= best_sim:
                    confidence[index] = 1.0
                else:
                    confidence[index] = _clip(1.0 - (best_sim - own) * 2.0, 0.5, 1.0)
                if _folder_key(info["path"]) != _folder_key(os.path.join(root, name)):
                    reasons[index] = f"İç içe klasörden ana dizindeki '{name}' klasörüne çıkarılıyor."
                else:
                    reasons[index] = f"Zaten '{name}' klasöründe ve içeriği buraya uyuyor."

        leftovers: list[int] = []
        for index in loose:
            ranked = sorted(((float(centered[index] @ centroids[key]), key) for key in folders), reverse=True)
            best_sim, best_key = ranked[0]
            runner_up = ranked[1][0] if len(ranked) > 1 else -1.0
            if best_sim >= ASSIGN_MIN_SIM:
                assigned[best_key].append(index)
                confidence[index] = _clip(0.6 * _clip(best_sim / 0.6) + 0.4 * _clip((best_sim - runner_up) / 0.2))
                reasons[index] = (
                    f"İçerik benzerliği '{os.path.basename(folders[best_key]['path'])}' klasörüyle "
                    f"%{round(best_sim * 100)}."
                )
            else:
                leftovers.append(index)

        results: list[dict] = []
        used: set[str] = set()
        cluster_id = 0
        for key in sorted(folders, key=lambda item: os.path.basename(folders[item]["path"]).casefold()):
            if not assigned[key]:
                continue
            raw_name = os.path.basename(folders[key]["path"])
            group = [documents[i] for i in assigned[key]]
            if _folder_matches_docs(raw_name, group):
                folder_name = raw_name
                existing_folder: str | None = folders[key]["path"]
            else:
                base = self._name_clusters({0: group})[0]
                folder_name, suffix = base, 2
                while folder_name.casefold() in used:
                    folder_name = f"{base} {suffix}"
                    suffix += 1
                existing_folder = None
                for idx in assigned[key]:
                    reasons[idx] = f"'{raw_name}' klasör adı içerikle uyuşmadığı için '{folder_name}' olarak düzenlendi."
            used.add(folder_name.casefold())
            results.append({
                "cluster_id": cluster_id,
                "folder_name": folder_name,
                "document_paths": [documents[i].file_path for i in assigned[key]],
                "existing_folder": existing_folder,
                "_indexes": assigned[key],
            })
            cluster_id += 1

        if leftovers:
            subset = [documents[i] for i in leftovers]
            sub_results = self._cluster_free(subset, embeddings[leftovers])
            for sub in sub_results:
                name, suffix = sub["folder_name"], 2
                while name.casefold() in used:
                    name = f"{sub['folder_name']} {suffix}"
                    suffix += 1
                used.add(name.casefold())
                position = {documents[i].file_path: i for i in leftovers}
                sub_indexes = [position[path] for path in sub["document_paths"]]
                series_reason = sub.pop("series", False)
                for idx in sub_indexes:
                    confidence[idx] = 0.35 if len(sub_indexes) == 1 else 0.75
                    if series_reason:
                        reasons[idx] = f"Dosya adları aynı '{name}' serisini gösterdiği için bu klasöre ayrıldı."
                    else:
                        reasons[idx] = f"İçerik benzerliğine göre yeni '{name}' klasörüne ayrıldı."
                results.append({
                    "cluster_id": cluster_id,
                    "folder_name": name,
                    "document_paths": sub["document_paths"],
                    "existing_folder": None,
                    "_indexes": sub_indexes,
                })
                cluster_id += 1

        for item in results:
            indexes = item.pop("_indexes")
            item["confidence"] = {documents[i].file_path: round(confidence.get(i, 0.5), 3) for i in indexes}
            item["reasons"] = {documents[i].file_path: reasons.get(i, "") for i in indexes}
            item["similar"] = self._similar(indexes, documents, centered)
        logger.info(
            "Existing-folder mode: {} documents, {} folders kept, {} loose files placed",
            len(documents), len(folders), len(loose) - len(leftovers),
        )
        return results

    @staticmethod
    def _similar(indexes: list[int], documents: list[DocumentAST], centered: np.ndarray) -> dict[str, list[dict]]:
        if len(indexes) < 2:
            return {}
        block = centered[indexes]
        sims = block @ block.T
        result: dict[str, list[dict]] = {}
        for row, index in enumerate(indexes):
            order = [col for col in np.argsort(-sims[row]) if col != row][:3]
            result[documents[index].file_path] = [
                {"path": documents[indexes[col]].file_path, "similarity": round(float(sims[row, col]), 3)}
                for col in order
            ]
        return result

    def _decorate(self, results: list[dict], documents: list[DocumentAST], centered: np.ndarray) -> None:
        """Confidence, reasons and nearest neighbours for the free (content-only) clustering path."""
        position = {document.file_path: index for index, document in enumerate(documents)}
        centroids = {
            item["cluster_id"]: _unit(centered[[position[p] for p in item["document_paths"]]].mean(axis=0))
            for item in results
        }
        for item in results:
            indexes = [position[p] for p in item["document_paths"]]
            confidence, reasons = {}, {}
            for index in indexes:
                own = float(centered[index] @ centroids[item["cluster_id"]])
                others = [float(centered[index] @ centroid) for key, centroid in centroids.items() if key != item["cluster_id"]]
                value = 0.8 if not others else _clip(0.5 + (own - max(others)) / 0.6)
                path = documents[index].file_path
                confidence[path] = round(value, 3)
                if item.get("series"):
                    reasons[path] = f"Dosya adları aynı seriyi gösterdiği için '{item['folder_name']}' klasörüne ayrıldı."
                else:
                    reasons[path] = f"İçerik benzerliğine göre '{item['folder_name']}' grubuna yerleştirildi."
            item["existing_folder"] = None
            item["confidence"] = confidence
            item["reasons"] = reasons
            item["similar"] = self._similar(indexes, documents, centered)

    @staticmethod
    def _dedup_representatives(centered: np.ndarray) -> tuple[list[int], np.ndarray]:
        """Collapse near-identical documents (cosine > 0.92) so a duplicate pair cannot fake a topic cluster."""
        similarity = centered @ centered.T
        representatives: list[int] = []
        redirect: list[int] = []
        for index in range(len(centered)):
            existing = next((rep for rep in representatives if similarity[index, rep] > 0.92), None)
            if existing is None:
                representatives.append(index)
                redirect.append(len(representatives) - 1)
            else:
                redirect.append(representatives.index(existing))
        return representatives, np.asarray(redirect, dtype=int)

    @classmethod
    def _hierarchical_auto(cls, embeddings: np.ndarray) -> np.ndarray:
        centered = center_normalize(np.asarray(embeddings, dtype=np.float64))
        unique_idx, redirect = cls._dedup_representatives(centered)
        unique = centered[unique_idx]
        count = len(unique)
        if count < 2 * MIN_CLUSTER_SIZE:
            return np.zeros(len(centered), dtype=int)
        upper = min(max(2, int(round(math.sqrt(count))) + 2), count // MIN_CLUSTER_SIZE, 15)
        best_labels = np.zeros(count, dtype=int)
        best_score = -1.0
        for k in range(2, upper + 1):
            labels = AgglomerativeClustering(n_clusters=k, metric="cosine", linkage="average").fit_predict(unique)
            sizes = list(Counter(labels.tolist()).values())
            if sum(1 for size in sizes if size >= MIN_CLUSTER_SIZE) < 2:
                continue
            tiny_docs = sum(size for size in sizes if size < MIN_CLUSTER_SIZE)
            raw_score = float(silhouette_score(unique, labels, metric="cosine"))
            score = raw_score * max(0.0, 1.0 - (tiny_docs / count) * 0.5)
            if score > best_score:
                best_score, best_labels = score, labels
        min_silhouette = max(0.05, 0.28 / math.sqrt(count))
        if best_score < min_silhouette:
            best_labels = np.zeros(count, dtype=int)
        logger.debug(
            "Chosen cluster count {} on {} unique docs (silhouette {:.3f}, threshold {:.3f})",
            len(set(best_labels)),
            count,
            best_score,
            min_silhouette,
        )
        return best_labels[redirect]

    @staticmethod
    def _pca_hdbscan(embeddings: np.ndarray) -> np.ndarray:
        # ponytail: PCA replaced UMAP to drop numba/llvmlite (~115 MB) from the installer.
        # Rows are unit-normalized, so euclidean distance is monotonic with cosine.
        from sklearn.cluster import HDBSCAN
        from sklearn.decomposition import PCA

        centered = center_normalize(np.asarray(embeddings, dtype=np.float64))
        reduced = PCA(n_components=min(20, *centered.shape), random_state=42).fit_transform(centered)
        return HDBSCAN(min_cluster_size=3, metric="euclidean", cluster_selection_method="eom").fit_predict(reduced)

    @staticmethod
    def _absorb_tiny_clusters(labels: np.ndarray) -> np.ndarray:
        """Single-document groups become one 'unclustered' bucket (-1) instead of one folder per file."""
        labels = np.asarray(labels, dtype=int).copy()
        sizes = Counter(labels.tolist())
        for label, size in sizes.items():
            if label != -1 and size < MIN_CLUSTER_SIZE:
                labels[labels == label] = -1
        if set(labels.tolist()) == {-1}:
            return np.zeros(len(labels), dtype=int)
        return labels

    @staticmethod
    def _name_clusters(groups: dict[int, list[DocumentAST]], readable: bool = True) -> dict[int, str]:
        """Class-based TF-IDF with lazy Zeyrek nominal lemmatization on top candidates per cluster."""
        counts: dict[int, Counter[str]] = {}
        surfaces: dict[int, dict[str, Counter[str]]] = {}
        for cluster_id, documents in groups.items():
            counter: Counter[str] = Counter()
            cluster_surfaces: dict[str, Counter[str]] = {}
            for document in documents:
                raw_stem = _CAMEL_RE.sub(r"\1 \2", Path(document.file_path).stem.replace("_", " ").replace("-", " "))
                stem_title = clean_title(raw_stem) or raw_stem
                title_text = f"{stem_title} {document.title[:120]}"
                text = " ".join(
                    [
                        title_text,
                        *(heading.text for heading in document.headings[:15]),
                        *document.defined_terms[:15],
                        *(paragraph[:250] for section in document.sections[:2] for paragraph in section.paragraphs[:2]),
                    ]
                )
                doc_stems: set[str] = set()
                for match in WORD_RE.findall(text):
                    lower = tr_lower(match)
                    folded_lower = ascii_fold(lower)
                    if lower in NAMING_STOP_WORDS or folded_lower in NAMING_STOP_WORDS or len(lower) < 3:
                        continue
                    stem_key = folded_lower[:5]
                    doc_stems.add(stem_key)
                    cluster_surfaces.setdefault(stem_key, Counter())[tr_casefold(match)] += 1
                counter.update(doc_stems)
                title_stems = {
                    ascii_fold(tr_lower(match))[:5]
                    for match in WORD_RE.findall(title_text)
                    if len(match) >= 3
                    and tr_lower(match) not in NAMING_STOP_WORDS
                    and ascii_fold(tr_lower(match)) not in NAMING_STOP_WORDS
                }
                counter.update(title_stems)
            counts[cluster_id] = counter
            surfaces[cluster_id] = cluster_surfaces
        document_frequency = Counter(word for counter in counts.values() for word in counter)
        total = len(counts)
        names: dict[int, str] = {}
        used: set[str] = set()
        for cluster_id in sorted(groups):
            if cluster_id == -1:
                base = "Ayrıştırılamayanlar" if readable else "Ayristirilamayan"
            elif readable and (series := Clusterer._series_name_for(groups[cluster_id])):
                base = series
            elif readable and (phrase := Clusterer._phrase_name(groups[cluster_id])):
                base = readable_folder_name(_display_case(phrase))
            else:
                ranked = sorted(
                    counts[cluster_id].items(),
                    key=lambda item: (-item[1] * (math.log((1 + total) / (1 + document_frequency[item[0]])) + 1), item[0]),
                )
                chosen: list[str] = []
                for stem_key, _ in ranked[:20]:
                    surface_counter = surfaces[cluster_id].get(stem_key)
                    surface = surface_counter.most_common(1)[0][0] if surface_counter else stem_key
                    word = nominal_lemma(surface)
                    if not word or len(word) < 3:
                        continue
                    if _objective_word(word):
                        continue
                    lower_word = tr_lower(word)
                    if lower_word in NAMING_STOP_WORDS or ascii_fold(lower_word) in NAMING_STOP_WORDS:
                        continue
                    folded = ascii_fold(word).casefold()
                    if any(folded[:4] == ascii_fold(existing).casefold()[:4] for existing in chosen):
                        continue
                    chosen.append(_title_word(word) if readable else _safe_folder_name(word).capitalize())
                    if len(chosen) == 2:
                        break
                if readable:
                    base = readable_folder_name(" ".join(chosen)) if chosen else readable_folder_name(groups[cluster_id][0].title)
                else:
                    base = _safe_folder_name("_".join(chosen)) if chosen else _safe_folder_name(groups[cluster_id][0].title)
            name, suffix = base, 2
            while name.casefold() in used:
                name = f"{base} {suffix}" if readable else f"{base}_{suffix}"
                suffix += 1
            used.add(name.casefold())
            names[cluster_id] = name
        return names

    @staticmethod
    def _phrase_name(documents: list[DocumentAST]) -> str | None:
        """Longest word sequence shared by most titles/file names: 'Linux ve Unix Temelleri' beats keyword soup.

        Filename-stem grams outrank PDF-metadata title grams (the user's own naming wins), and
        objective-boilerplate words ('...açıklayabilme') plus institution cover text
        ('Anadolu Üniversitesi Açıköğretim Sistemi') never become folder names.
        """
        if len(documents) < 2:
            return None

        def tokens_of(text: str) -> list[tuple[str, str]]:
            spaced = _CAMEL_RE.sub(r"\1 \2", text[:120])
            return [(ascii_fold(tr_lower(match)), match) for match in WORD_RE.findall(spaced)]

        def grams(word_tokens: list[tuple[str, str]], strict: bool) -> dict[tuple[str, ...], str]:
            found: dict[tuple[str, ...], str] = {}
            for size in range(1, 5):
                for start in range(len(word_tokens) - size + 1):
                    window = word_tokens[start:start + size]
                    folded = tuple(item[0] for item in window)
                    if any(item in _PHRASE_SKIP or item in _INSTITUTION_WORDS or _objective_word(item) for item in folded):
                        continue
                    if strict and (folded[0] in NAMING_STOP_WORDS or folded[-1] in NAMING_STOP_WORDS):
                        continue
                    found.setdefault(folded, " ".join(item[1] for item in window))
            return found

        per_document: list[dict[tuple[str, ...], str]] = []
        stem_presence: Counter[tuple[str, ...]] = Counter()
        for document in documents:
            raw_stem = _CAMEL_RE.sub(r"\1 \2", Path(document.file_path).stem.replace("_", " ").replace("-", " "))
            stem_text = clean_title(raw_stem) or raw_stem
            merged: dict[tuple[str, ...], str] = grams(tokens_of(stem_text), strict=False)
            stem_presence.update(merged.keys())
            for gram, surface in grams(tokens_of(document.title[:120]), strict=True).items():
                merged.setdefault(gram, surface)
            per_document.append(merged)
        counts = Counter(key for gram in per_document for key in gram)
        best: tuple[tuple[int, int, int], tuple[str, ...]] | None = None
        for key, count in counts.items():
            from_stem = stem_presence[key] >= 2
            needed = 2 if from_stem else max(2, math.ceil((0.25 if len(key) >= 2 else 0.6) * len(documents)))
            if count < needed:
                continue
            letters = sum(len(part) for part in key)
            if len(key) == 1 and letters < 5:
                continue
            score = (len(key) + (2 if from_stem else 0), count, letters)
            if best is None or score > best[0]:
                best = (score, key)
        if best is None:
            return None
        return next(gram[best[1]] for gram in per_document if best[1] in gram)

    @classmethod
    def _series_name_for(cls, documents: list[DocumentAST]) -> str | None:
        """Folder name from a shared filename series ('Genel muhasebe 1..4.Ünite' -> 'Genel Muhasebe')."""
        if len(documents) < 3:
            return None
        entries = [_series_key(Path(document.file_path).stem) for document in documents]
        if any(entry is None for entry in entries):
            return None
        keys = [entry[0] for entry in entries]
        shortest = min(keys, key=len)
        if not all(other[:len(shortest)] == shortest for other in keys):
            return None
        return cls._display_from([entry[1] for entry in entries], depth=min(len(entry[1]) for entry in entries))

    @staticmethod
    def _display_from(displays: list[list[str]], depth: int) -> str:
        """Name a series group by the words its members' file names share, most common spelling wins."""
        depth = max(1, min(depth, min(len(item) for item in displays)))
        words: list[str] = []
        for position in range(depth):
            counter = Counter(item[position] for item in displays if len(item) > position)
            words.append(counter.most_common(1)[0][0])
        return readable_folder_name(_display_case(" ".join(words)))

    @classmethod
    def _prefix_series_groups(cls, documents: list[DocumentAST]) -> tuple[list[list[int]], list[int]]:
        """Group loose documents whose FILE NAMES declare a common series (course + unit numbering).

        Filename prefixes are the user's own labelling and far stronger evidence than static
        embeddings for course material: 'iktisat 1.Ünite.pdf' … 'ikti...sat 4.Ünite.pdf' belong
        together whatever the OCR'd body text says. Returns (series_groups, rest_indexes).
        """
        keys: list[tuple[tuple[str, ...], list[str]] | None] = [
            _series_key(Path(document.file_path).stem) for document in documents
        ]
        parent = list(range(len(documents)))

        def find(index: int) -> int:
            while parent[index] != index:
                parent[index] = parent[parent[index]]
                index = parent[index]
            return index

        for first in range(len(documents)):
            if keys[first] is None:
                continue
            for second in range(first + 1, len(documents)):
                if keys[second] is None:
                    continue
                first_key, second_key = keys[first][0], keys[second][0]
                shorter, longer = sorted((first_key, second_key), key=len)
                if longer[:len(shorter)] == shorter:
                    parent[find(second)] = find(first)

        members: dict[int, list[int]] = {}
        for index in range(len(documents)):
            if keys[index] is not None:
                members.setdefault(find(index), []).append(index)
        series_groups = [group for group in members.values() if len(group) >= MIN_PREFIX_GROUP]
        series_indexes = {index for group in series_groups for index in group}
        rest = [index for index in range(len(documents)) if index not in series_indexes]
        return series_groups, rest
