"""Regression tests for the analysis module (signals, clustering, gaps, duplicates, sequencing, transactions)."""

from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path

import numpy as np

from app.database.db import Database
from app.database.repository import Repository
from app.filesystem.transaction_manager import TransactionManager
from app.intelligence.clusterer import Clusterer, _objective_word, _safe_folder_name, _series_key
from app.intelligence.embedder import Embedder
from app.intelligence.gap_detector import GapDetector
from app.intelligence.sequencer_dag import PrerequisiteSequencer
from app.intelligence.text_utils import ascii_fold, nominal_lemma, tr_lower
from app.models.api_schema import PlanOperation
from app.models.ast_schema import DocumentAST, HeadingNode, SectionNode, SequenceSignal
from app.parsers.base_parser import clean_title, extract_sequence_signals
from app.parsers.text_parser import TextParser

TOPICS = {
    "regresyon": [
        "Doğrusal regresyon bağımlı değişkeni bağımsız değişkenlerle açıklar. En küçük kareler yöntemi hata kareleri toplamını minimize eder. Katsayılar, artıklar ve R kare değeri modelin başarısını gösterir.",
        "Çoklu regresyonda birden fazla bağımsız değişken kullanılır. Çoklu doğrusal bağlantı sorunu katsayıların kararsız olmasına yol açar. Regresyon katsayılarının anlamlılığı t testi ile incelenir.",
        "Düzenlileştirme yöntemleri regresyon modelinde aşırı öğrenmeyi azaltır. Ridge ve lasso regresyon katsayıları küçültür. Regresyon modelinde ceza terimi eklenir.",
        "Lojistik regresyon ikili sınıflandırma için kullanılır. Sigmoid fonksiyonu olasılık üretir. Regresyon katsayıları olasılık oranı olarak yorumlanır.",
    ],
    "agac": [
        "Karar ağaçları veriyi özelliklere göre dallara ayırır. Entropi ve gini saf olmama ölçütleridir. Ağaç yapısında düğümler, yapraklar ve dallar bulunur.",
        "Ağaç budama aşırı öğrenmeyi engeller. Karar ağacında derinlik sınırı belirlenir. Yaprak düğümlerinde minimum örnek sayısı kontrol edilir.",
        "Rastgele orman birçok karar ağacının topluluğudur. Her ağaç veri örneklemesiyle eğitilir. Ormanda oylama ile sınıf belirlenir.",
        "Gradyan artırma ağaçları art arda ekler. Her yeni ağaç önceki ağaçların hatasını öğrenir. Artırma yöntemlerinde öğrenme oranı ağaç sayısı ile dengelenir.",
    ],
    "sinir": [
        "Yapay sinir ağları nöronlardan oluşan katmanlı modellerdir. Ağırlıklar ve bias değerleri öğrenilir. Aktivasyon fonksiyonları doğrusal olmayan dönüşüm sağlar.",
        "Geri yayılım algoritması gradyanları katmanlar boyunca hesaplar. Zincir kuralı sinir ağında kullanılır. Kayıp fonksiyonu ağırlıkların güncellenmesini yönlendirir.",
        "Evrişimli sinir ağları görüntülerde filtre kullanır. Evrişim katmanı özellik haritaları üretir. Havuzlama boyutu azaltır.",
        "Tekrarlayan sinir ağları dizi verisini işler. LSTM hücreleri uzun bağımlılıkları öğrenir. Sinir ağı zaman serilerinde kullanılır.",
    ],
}


def parse_corpus(root: Path, topics: dict[str, list[str]], numbered: bool = False) -> tuple[list[DocumentAST], list[str]]:
    documents, truth = [], []
    for topic, bodies in topics.items():
        for index, body in enumerate(bodies, 1):
            path = root / (f"{index:02d}_{topic}.md" if numbered else f"{topic}_{chr(96 + index)}.md")
            path.write_text(f"# {topic.capitalize()} {chr(64 + index)}\n\n{body}\n", encoding="utf-8")
            documents.append(TextParser().parse(path))
            truth.append(topic)
    return documents, truth


def make_document(path: str, title: str, *, defined=(), referenced=(), signals=(), text="x", sha=None) -> DocumentAST:
    return DocumentAST(
        file_path=path, sha256_hash=sha or hashlib.sha256(path.encode()).hexdigest(), file_size=1, extension=".md",
        title=title, headings=[HeadingNode(level=1, text=title)], sections=[SectionNode(paragraphs=[text])],
        defined_terms=list(defined), referenced_terms=list(referenced), explicit_sequence_signals=list(signals),
    )


class SequenceSignalTests(unittest.TestCase):
    def numbers(self, name: str, text: str = "") -> list[tuple[str, int]]:
        return [(s.kind, s.number) for s in extract_sequence_signals(Path(name), text) if s.number is not None]

    def test_common_filename_styles_are_detected(self) -> None:
        self.assertEqual(self.numbers("Hafta_3.pdf"), [("hafta", 3)])
        self.assertEqual(self.numbers("week-02.pptx"), [("week", 2)])
        self.assertEqual(self.numbers("Lecture_04_Trees.pdf"), [("lecture", 4)])
        self.assertIn(("hafta", 1), self.numbers("1. Hafta Giriş.pdf"))
        self.assertEqual(self.numbers("03_Regresyon.pdf"), [("prefix", 3)])
        self.assertEqual(self.numbers("Ders II - Temel.md"), [("ders", 2)])
        self.assertEqual(self.numbers("VTYS_H06.pdf"), [("hafta", 6)])
        self.assertEqual(self.numbers("d3 (1).pdf"), [("ders", 3)])

    def test_turkish_words_are_not_read_as_roman_numerals(self) -> None:
        for text in ("Konum bilgisi", "Dersim programı", "Dersi veren öğretim üyesi", "Bölümde anlatılan"):
            self.assertEqual(self.numbers("notlar.md", text), [], text)
        self.assertEqual(self.numbers("2024_notlar.pdf"), [])  # a year is not an ordinal

    def test_turkish_date_format_is_understood(self) -> None:
        signals = extract_sequence_signals(Path("x.md"), "Tarih 12.10.2025")
        self.assertEqual([s.date_iso for s in signals if s.kind == "date"], ["2025-10-12"])

    def test_clean_title_strips_office_boilerplate_and_rejects_junk(self) -> None:
        self.assertEqual(clean_title("Microsoft Word - 11.Hafta Notları.docx"), "11.Hafta Notları")
        self.assertEqual(clean_title("Microsoft PowerPoint - d3.ppt"), "")
        self.assertEqual(clean_title("PowerPoint Presentation"), "")
        self.assertEqual(clean_title("Slide 1"), "")
        self.assertEqual(clean_title("44.sayı.indd"), "")
        self.assertEqual(clean_title("Article_2013_1_4_03"), "")
        self.assertEqual(clean_title("66"), "")


class ClusteringTests(unittest.TestCase):
    def test_three_topics_give_three_clean_clusters(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            documents, truth = parse_corpus(Path(temporary), TOPICS)
            groups = Clusterer().cluster(documents, Embedder().embed_documents(documents))
        self.assertEqual(len(groups), 3)
        by_path = {d.file_path: t for d, t in zip(documents, truth)}
        for group in groups:
            self.assertEqual(len({by_path[p] for p in group["document_paths"]}), 1)
        names = [g["folder_name"] for g in groups]
        self.assertEqual(len(set(names)), 3)  # folder names are unique
        for folder_name in names:
            self.assertNotIn("Ayirir", folder_name)
            self.assertNotIn("Kullanilir", folder_name)

    def test_zeyrek_nominal_lemma_cleans_turkish_folder_names(self) -> None:
        self.assertEqual(nominal_lemma("ağaçları"), "ağaç")
        self.assertEqual(nominal_lemma("sınıflandırmanın"), "sınıflandırma")
        self.assertIsNone(nominal_lemma("ayırır"))
        self.assertIsNone(nominal_lemma("kullanılır"))

    def test_duplicate_copy_does_not_split_topic_into_separate_pair_cluster(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            documents, truth = parse_corpus(root, TOPICS)
            copy_path = root / "regresyon_d_kopya.md"
            copy_path.write_text((root / "regresyon_d.md").read_text(encoding="utf-8"), encoding="utf-8")
            documents.append(TextParser().parse(copy_path))
            truth.append("regresyon")
            groups = Clusterer().cluster(documents, Embedder().embed_documents(documents))
        self.assertEqual(len(groups), 3)

    def test_one_topic_stays_one_cluster(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            documents, _ = parse_corpus(Path(temporary), {"regresyon": TOPICS["regresyon"]})
            groups = Clusterer().cluster(documents, Embedder().embed_documents(documents))
        self.assertEqual(len(groups), 1)

    def test_dotless_i_survives_in_folder_names(self) -> None:
        self.assertEqual(_safe_folder_name("Sınıflandırma Değerlendirme"), "Siniflandirma_Degerlendirme")
        self.assertEqual(_safe_folder_name("İleri Istatistik"), "Ileri_Istatistik")

    def test_series_key_skips_series_markers_and_institution_words(self) -> None:
        key, display = _series_key("isletme ilkeleri 3.Ünite")
        self.assertEqual(key, ("isletme", "ilkeleri"))
        self.assertEqual(display, ["isletme", "ilkeleri"])
        key, display = _series_key("Genel muhasebe 1.Ünite")
        self.assertEqual(key, ("muhasebe",))  # 'genel' is a naming stop word
        self.assertEqual(display, ["Genel", "muhasebe"])
        self.assertEqual(_series_key("Genel muhasebe çıkmış 2023")[0], ("muhasebe",))
        # institution cover text may never become a series identity
        self.assertEqual(_series_key("Anadolu Üniversitesi Açıköğretim Sistemi")[0], ("anadolu",))
        self.assertIsNone(_series_key("2023"))

    def test_objective_words_are_detected(self) -> None:
        self.assertTrue(_objective_word("açıklayabilme"))
        self.assertTrue(_objective_word("Kullanabilir"))
        self.assertFalse(_objective_word("muhasebe"))
        self.assertFalse(_objective_word("genel"))
        self.assertFalse(_objective_word("bilim"))

    def test_aou_unit_series_form_clean_course_clusters(self) -> None:
        """AÖF-style corpus: leaked objective titles ('...açıklayabilme 2'), 'gen_muh_01' metadata
        titles and institution covers must not poison names, and unit files must stay per course."""
        shared = "Anadolu Üniversitesi Açıköğretim Sistemi bu ünite sonunda öğrenciler konunun özelliklerini açıklayabilme becerisi kazanır."
        courses = {
            "BT": "Bilişim teknolojileri bilgisayar donanım yazılım ağ güvenliği temel kavramlar.",
            "iktişat": "İktisat arz talep piyasa denge fiyat üretici tüketici temel kavramlar.",
            "Genel muhasebe": "Muhasebe hesap defter yevmiye kayıt bilanço gelir tablosu temel kavramlar.",
        }
        titles = {
            "BT": "Bilişim Teknolojisinin Doğuşu {n} Bilişim teknolojisinin doğuşunu açıklayabilme {n}",
            "iktişat": "Temel Kavramlar {n} İktisadın temel kavramlarını açıklayabilme {n}",
            "Genel muhasebe": "gen_muh_{n:02d}",
        }
        documents: list[DocumentAST] = []
        for course, body in courses.items():
            for number in range(1, 5):
                documents.append(
                    make_document(f"{course} {number}.Ünite.md", titles[course].format(n=number), text=f"{shared} {body}")
                )
        documents.append(make_document("Genel muhasebe çıkmış 2023.md", "çıkmış sorular açıklayabilme", text=shared))
        documents.append(make_document("İktisat Giris 2021.md", "Anadolu Üniversitesi Açıköğretim Sistemi", text=shared))
        documents.append(make_document("isletme.pdf", "Anadolu Üniversitesi", text="İşletme yönetim planlama organizasyon liderlik kavramlar."))

        groups = Clusterer().cluster(documents, Embedder().embed_documents(documents))
        self.assertEqual(len(groups), 4)
        names = [ascii_fold(tr_lower(group["folder_name"])) for group in groups]
        for forbidden in ("aciklayabilme", "gen muh", "anadolu", "universite", "acikogretim", "ozelliklerini"):
            for name in names:
                self.assertNotIn(forbidden, name)
        folder_of = {Path(path).name: group["folder_name"] for group in groups for path in group["document_paths"]}
        for course in courses:
            folders = {folder_of[f"{course} {number}.Ünite.md"] for number in range(1, 5)}
            self.assertEqual(len(folders), 1, f"{course} units must stay in one folder")
            folded = ascii_fold(tr_lower(next(iter(folders))))
            self.assertIn(ascii_fold(tr_lower(course.split()[-1])), folded)

    def test_aou_seeded_mode_keeps_user_folder_and_names_series(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            exam_dir = root / "çıkmış sorular"
            documents: list[DocumentAST] = []
            for stem in ("BT 2021.pdf", "Genel muhasebe çıkmış 2023.pdf", "iktisatara1.pdf"):
                documents.append(
                    make_document(
                        str(exam_dir / stem), "Genel muhasebe çıkmış sorular ve cevap anahtarı",
                        text="çıkmış sınav sorular cevap seçenekleri doğru yanlış değerlendirme puanlama.",
                    )
                )
            shared = "Anadolu Üniversitesi Açıköğretim Sistemi ders kitabı ünite sonunda temel kavramları açıklayabilme."
            for number in range(1, 5):
                documents.append(make_document(str(root / f"BT {number}.Ünite.md"), f"Bilişim teknolojisi ünite {number}", text=f"{shared} bilgisayar donanım yazılım ağ teknolojileri."))
                documents.append(make_document(str(root / f"iktişat {number}.Ünite.md"), f"Temel Kavramlar {number} açıklayabilme {number}", text=f"{shared} arz talep piyasa denge fiyat üretici."))

            groups = Clusterer().cluster(documents, Embedder().embed_documents(documents), root=root, respect_existing=True)
            self.assertEqual(len(groups), 3)
            exam_groups = [group for group in groups if group.get("existing_folder")]
            self.assertEqual(len(exam_groups), 1)
            self.assertEqual(exam_groups[0]["folder_name"], "çıkmış sorular")
            self.assertTrue(all(Path(path).parent.name == "çıkmış sorular" for path in exam_groups[0]["document_paths"]))
            exam_paths = set(exam_groups[0]["document_paths"])
            unit_paths = {str(root / f"{course} {number}.Ünite.md") for course in ("BT", "iktişat") for number in range(1, 5)}
            self.assertFalse(exam_paths & unit_paths, "unit files must not land in the exam folder")
            folder_of = {Path(path).name: group["folder_name"] for group in groups for path in group["document_paths"]}
            for course, token in (("BT", "bt"), ("iktişat", "iktisat")):
                folders = {folder_of[f"{course} {number}.Ünite.md"] for number in range(1, 5)}
                self.assertEqual(len(folders), 1, f"{course} units must stay in one folder")
                self.assertIn(token, ascii_fold(tr_lower(next(iter(folders)))))
            for group in groups:
                name = ascii_fold(tr_lower(group["folder_name"]))
                for forbidden in ("aciklayabilme", "gen muh", "anadolu", "universite", "acikogretim"):
                    self.assertNotIn(forbidden, name)


class GapAndDuplicateTests(unittest.TestCase):
    def test_first_documents_definitions_are_remembered(self) -> None:
        docs = [
            make_document("a.md", "A", defined=["Entropi"], referenced=["entropi"]),
            make_document("b.md", "B", referenced=["gini"]),
            make_document("c.md", "C", referenced=["entropi", "budama"]),
        ]
        vectors = {"a.md": np.array([1.0, 0.0, 0.0]), "b.md": np.array([0.95, 0.05, 0.0]), "c.md": np.array([0.0, 0.0, 1.0])}
        warnings = GapDetector().detect_gaps(docs, vectors)
        topics = [w.inferred_topic for w in warnings if w.kind == "unexplained_prerequisite"]
        self.assertEqual(topics, ["budama"])  # 'entropi' was defined by the first document

    def test_real_jump_is_flagged_and_smooth_sequence_is_not(self) -> None:
        def run(vectors: list[list[float]]) -> int:
            docs = [make_document(f"d{i}.md", f"D{i}", referenced=[f"yeni{i}"]) for i in range(len(vectors))]
            return len(GapDetector().detect_gaps(docs, {d.file_path: np.array(v) for d, v in zip(docs, vectors)}))
        smooth = [[1, 0.0], [0.99, 0.14], [0.96, 0.28], [0.91, 0.41], [0.84, 0.54]]
        jump = [[1, 0.0], [0.99, 0.14], [0.96, 0.28], [-0.2, 0.98], [-0.3, 0.95]]
        self.assertEqual(run(smooth), 0)
        self.assertGreaterEqual(run(jump), 1)

    def test_ordinal_warnings_are_capped_and_scheme_aware(self) -> None:
        def sig(kind: str, number: int) -> list[SequenceSignal]:
            return [SequenceSignal(kind=kind, value=f"{kind} {number}", number=number, source="filename")]
        far = [make_document("a.md", "A", signals=sig("ders", 1)), make_document("b.md", "B", signals=sig("ders", 900))]
        self.assertEqual(len(GapDetector().detect_gaps(far, {})), 1)
        mixed = [make_document("a.md", "A", signals=sig("ders", 1)), make_document("b.md", "B", signals=sig("lab", 7))]
        self.assertEqual(GapDetector().detect_gaps(mixed, {}), [])

    def test_duplicates_exact_version_and_distinct_lectures(self) -> None:
        def words(prefix: str) -> str:  # tokenizer ignores digits, so build distinct letter-only words
            return " ".join(prefix + chr(97 + i // 26 % 26) + chr(97 + i % 26) for i in range(200))

        body = words("kelime")
        edited = body + " ek paragraf"
        docs = [
            make_document("a/ders.md", "Ders", text=body, sha="1" * 64),
            make_document("b/ders_kopya.md", "Ders", text=body, sha="1" * 64),
            make_document("c/ders_v2.md", "Ders", text=edited, sha="2" * 64),
            make_document("d/baska.md", "Baska", text=words("baska"), sha="3" * 64),
        ]
        vectors = np.eye(4)
        pairs = {(Path(p.first_path).parent.name, Path(p.second_path).parent.name) for p in GapDetector().detect_duplicates(docs, vectors)}
        self.assertEqual(pairs, {("a", "b"), ("a", "c"), ("b", "c")})


class SequencerTests(unittest.TestCase):
    def test_without_evidence_order_follows_natural_filenames(self) -> None:
        docs = [make_document(f"/x/{name}.md", name, text="alfa beta") for name in ("not_10", "not_2", "not_1")]
        result = PrerequisiteSequencer().sequence(docs)
        self.assertEqual([Path(d.file_path).stem for d in result.ordered], ["not_1", "not_2", "not_10"])
        self.assertEqual(result.edges, [])  # no invented edges

    def test_numeric_prefix_orders_documents(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            documents, _ = parse_corpus(Path(temporary), {"agac": TOPICS["agac"]}, numbered=True)
            shuffled = [documents[2], documents[0], documents[3], documents[1]]
            result = PrerequisiteSequencer().sequence(shuffled)
        self.assertEqual([Path(d.file_path).name[:2] for d in result.ordered], ["01", "02", "03", "04"])


class CacheAndTransactionTests(unittest.TestCase):
    def test_outdated_cache_is_discarded(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            database = Database(Path(temporary) / "s.sqlite3")
            database.initialize()
            repository = Repository(database)
            repository.save_cached_document("h" * 64, "x.md", "{}")
            with database.connect() as connection:
                connection.execute("PRAGMA user_version = 1")
            database.initialize()
            self.assertIsNone(repository.get_cached_document("h" * 64))

    def _manager(self, root: Path) -> TransactionManager:
        database = Database(root / "state.sqlite3")
        database.initialize()
        return TransactionManager(Repository(database))

    @staticmethod
    def _operation(source: Path, target: Path) -> PlanOperation:
        return PlanOperation(
            original_path=str(source), new_path=str(target), op_type="move",
            file_hash=hashlib.sha256(source.read_bytes()).hexdigest(),
        )

    def test_two_files_cannot_share_a_destination(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            first, second = root / "a.txt", root / "b.txt"
            first.write_text("1"), second.write_text("2")
            target = root / "Kurs" / "01_ders.txt"
            with self.assertRaisesRegex(ValueError, "same destination"):
                self._manager(root).create_dry_run_plan(root, [self._operation(first, target), self._operation(second, root / "Kurs" / "01_DERS.txt")])

    def test_rollback_continues_when_a_moved_file_was_deleted(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            first, second = root / "a.txt", root / "b.txt"
            first.write_text("1"), second.write_text("2")
            manager = self._manager(root)
            plan = manager.create_dry_run_plan(root, [
                self._operation(first, root / "K" / "01_a.txt"), self._operation(second, root / "K" / "02_b.txt"),
            ])
            manager.execute_batch(plan.batch_id)
            (root / "K" / "02_b.txt").unlink()  # the user deletes one organized file
            result = manager.rollback_batch(plan.batch_id)
            self.assertEqual(result["status"], "rolled_back")
            self.assertEqual(len(result["missing_files"]), 1)
            self.assertTrue(first.is_file())


class EndToEndAnalysisTests(unittest.TestCase):
    def test_analysis_pipeline_returns_a_valid_response(self) -> None:
        from app.main import _run_analysis

        with tempfile.TemporaryDirectory() as temporary:
            documents, _ = parse_corpus(Path(temporary), TOPICS, numbered=True)
            response, cluster_data = _run_analysis(documents, Embedder())
        self.assertEqual(len(response.clusters), 3)
        self.assertEqual(len(cluster_data), 3)
        self.assertEqual(sorted(response.ordered_paths), sorted(d.file_path for d in documents))
        self.assertIn(response.embedding_provider, ("local-hashing-cpu", "model2vec-cpu"))
        for cluster in response.clusters:  # inside each topic the 01..04 prefixes drive the order
            names = [Path(p).name[:2] for p in response.ordered_paths if p in cluster.document_paths]
            self.assertEqual(names, ["01", "02", "03", "04"])

    def test_model2vec_embedder_pools_views_and_uses_cache(self) -> None:
        class DummyModel2Vec:
            def encode(self, texts: list[str], show_progressbar: bool = False) -> np.ndarray:
                out = np.zeros((len(texts), 8), dtype=np.float32)
                for idx, text in enumerate(texts):
                    digest = hashlib.sha256(text.encode("utf-8")).digest()[:8]
                    out[idx] = np.frombuffer(digest, dtype=np.uint8).astype(np.float32) + 1.0
                return out

        with tempfile.TemporaryDirectory() as temporary:
            database = Database(Path(temporary) / "s.sqlite3")
            database.initialize()
            repository = Repository(database)
            embedder = Embedder(repository=repository, model2vec_model=DummyModel2Vec())
            docs = [
                make_document("ders1.md", "Karar Ağaçları", text="Entropi ve gini ile dallara ayrılır."),
                make_document("ders2.md", "Doğrusal Regresyon", text="En küçük kareler yöntemi."),
            ]
            matrix = embedder.embed_documents(docs)
            self.assertEqual(embedder.provider, "model2vec-cpu")
            self.assertEqual(matrix.shape, (2, 8))
            self.assertTrue(np.allclose(np.linalg.norm(matrix, axis=1), 1.0, atol=1e-5))
            cached = repository.get_cached_document(docs[0].sha256_hash)
            self.assertIsNotNone(cached)
            self.assertIsNotNone(cached["embedding"])
            self.assertTrue(np.allclose(matrix, embedder.embed_documents(docs), atol=1e-5))

    def test_onnx_embedder_batches_views_without_changing_embeddings(self) -> None:
        class DummyModel2Vec:
            def encode(self, texts: list[str], show_progressbar: bool = False) -> np.ndarray:
                return np.ones((len(texts), 2), dtype=np.float32)

        class Input:
            name = "input_ids"
            shape = [None, None]

        class MaskInput:
            name = "attention_mask"
            shape = [None, None]

        class Output:
            name = "sentence_embedding"

        class Tokenizer:
            def __call__(self, texts, **kwargs):
                values = [texts] if isinstance(texts, str) else texts
                tokens = [[len(word) for word in text.split()[:512]] or [1] for text in values]
                width = max(map(len, tokens))
                input_ids = np.zeros((len(tokens), width), dtype=np.int64)
                attention_mask = np.zeros_like(input_ids)
                for index, row in enumerate(tokens):
                    input_ids[index, :len(row)] = row
                    attention_mask[index, :len(row)] = 1
                return {"input_ids": input_ids, "attention_mask": attention_mask}

        class Session:
            def __init__(self) -> None:
                self.calls = 0

            def get_inputs(self):
                return [Input(), MaskInput()]

            def get_outputs(self):
                return [Output()]

            def run(self, _outputs, feed):
                self.calls += 1
                ids = feed["input_ids"]
                mask = feed["attention_mask"]
                sums = (ids * mask).sum(axis=1)
                counts = mask.sum(axis=1)
                return [np.stack((sums, counts), axis=1).astype(np.float32)]

        embedder = Embedder(model2vec_model=DummyModel2Vec())
        embedder._session = Session()
        embedder._tokenizer = Tokenizer()
        documents = [
            make_document("ders1.md", "Karar Ağaçları", text="Entropi ve gini ile dallara ayrılır."),
            make_document("ders2.md", "Doğrusal Regresyon", text="En küçük kareler yöntemi."),
        ]

        actual = embedder.embed_documents(documents)
        self.assertEqual(embedder._session.calls, 1)
        expected = []
        for document in documents:
            views = embedder._views(document, "passage: ")
            vectors = [embedder._onnx_encode(text) for text in views]
            vector = 0.45 * vectors[0] + 0.35 * vectors[1] + 0.20 * vectors[2]
            expected.append(vector / np.linalg.norm(vector))
        np.testing.assert_allclose(actual, np.asarray(expected), rtol=1e-6, atol=1e-6)

    def test_scanned_pdf_extracts_text_via_rapidocr(self) -> None:
        import pymupdf
        from app.parsers.pdf_parser import PDFParser

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            src = pymupdf.open()
            p1 = src.new_page(width=400, height=200)
            p1.insert_text((36, 80), "Karar Agaclari Ders Notlari", fontsize=22)
            img_bytes = p1.get_pixmap(dpi=150).tobytes("png")
            src.close()

            scanned_path = root / "scanned_lecture.pdf"
            scanned = pymupdf.open()
            sp = scanned.new_page(width=400, height=200)
            sp.insert_image(sp.rect, stream=img_bytes)
            scanned.save(scanned_path)
            scanned.close()

            parsed = PDFParser().parse(scanned_path)
            self.assertIn("Karar", parsed.full_text)

    def test_pptx_slide_without_title_parses_cleanly(self) -> None:
        from pptx import Presentation
        from app.parsers.pptx_parser import PPTXParser

        with tempfile.TemporaryDirectory() as temporary:
            pptx_path = Path(temporary) / "notitle.pptx"
            prs = Presentation()
            blank_layout = prs.slide_layouts[6]
            slide = prs.slides.add_slide(blank_layout)
            box = slide.shapes.add_textbox(100, 100, 400, 200)
            box.text_frame.text = "Başlıksız slayt içeriği ve veri analitiği notları."
            prs.save(pptx_path)

            parsed = PPTXParser().parse(pptx_path)
            self.assertEqual(parsed.sections[0].heading, "")
            self.assertIn("veri analitiği", parsed.full_text)


if __name__ == "__main__":
    unittest.main()
