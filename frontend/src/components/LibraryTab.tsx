import { BookOpen, FolderSearch, LoaderCircle, RefreshCw, Search } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../services/api";
import { fileName } from "../lib/paths";
import type { LibraryResponse, SearchMode, SearchResponse } from "../types";

const MODES: { id: SearchMode; label: string; hint: string }[] = [
  { id: "hybrid", label: "Hibrit", hint: "Tam metin + anlam birleşik sıralama" },
  { id: "fts", label: "Tam Metin", hint: "Birebir kelime eşleşmesi" },
  { id: "dense", label: "Anlam", hint: "Anlamsal olarak benzer belgeler" },
];

/** \x01/\x02 sentinel çiftlerini <mark> düğümlerine çevirir; içerik asla HTML olarak akmaz. */
function Snippet({ text }: { text: string }) {
  // Backend contract: match delimiters are \x01/\x02, not user input validation.
  // eslint-disable-next-line no-control-regex
  const parts = text.split(/[\x01\x02]/);
  return (
    <p className="kitap-snippet">
      {parts.map((part, index) => (index % 2 === 1 ? <mark key={index}>{part}</mark> : <span key={index}>{part}</span>))}
    </p>
  );
}

function formatChars(chars: number): string {
  return chars >= 1000 ? `${(chars / 1000).toFixed(1)}k karakter` : `${chars} karakter`;
}

function formatUpdated(updatedAt: string): string {
  if (!updatedAt) return "";
  const date = new Date(updatedAt);
  return Number.isNaN(date.getTime()) ? "" : date.toLocaleString("tr-TR", { dateStyle: "short", timeStyle: "short" });
}

export function LibraryTab({ onOpenFile }: { onOpenFile: (path: string, revealInFolder: boolean) => void }) {
  const [query, setQuery] = useState("");
  const [mode, setMode] = useState<SearchMode>("hybrid");
  const [search, setSearch] = useState<SearchResponse | null>(null);
  const [searching, setSearching] = useState(false);
  const [library, setLibrary] = useState<LibraryResponse | null>(null);
  const [libraryBusy, setLibraryBusy] = useState(false);
  const [reindexing, setReindexing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const searchSeq = useRef(0);

  const loadLibrary = useCallback(async () => {
    setLibraryBusy(true);
    try {
      setLibrary(await api.library());
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Kitaplık yüklenemedi.");
    } finally {
      setLibraryBusy(false);
    }
  }, []);

  useEffect(() => {
    void loadLibrary();
  }, [loadLibrary]);

  useEffect(() => {
    const trimmed = query.trim();
    if (!trimmed) {
      setSearch(null);
      setSearching(false);
      return;
    }
    const seq = ++searchSeq.current;
    setSearching(true);
    const timer = window.setTimeout(async () => {
      try {
        const result = await api.searchLibrary(trimmed, mode, 30);
        if (seq !== searchSeq.current) return;
        setSearch(result);
        setError(null);
      } catch (err) {
        if (seq !== searchSeq.current) return;
        setSearch(null);
        setError(err instanceof Error ? err.message : "Arama başarısız.");
      } finally {
        if (seq === searchSeq.current) setSearching(false);
      }
    }, 300);
    return () => window.clearTimeout(timer);
  }, [query, mode]);

  const reindex = async () => {
    setReindexing(true);
    try {
      await api.reindexLibrary();
      await loadLibrary();
      const trimmed = query.trim();
      if (trimmed) {
        setSearch(await api.searchLibrary(trimmed, mode, 30));
      }
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Dizin yenilenemedi.");
    } finally {
      setReindexing(false);
    }
  };

  const status = library?.status;
  const activeMode = MODES.find((item) => item.id === mode) ?? MODES[0];

  return (
    <div className="kitap">
      <div className="kitap-bar">
        <label className="kitap-search">
          <Search size={15} />
          <input
            type="text"
            value={query}
            placeholder="Kitaplıktaki belgelerde ara..."
            onChange={(event) => setQuery(event.target.value)}
            aria-label="Kitaplık araması"
          />
          {searching && <LoaderCircle size={15} className="spin" />}
        </label>
        <div className="kitap-modes" role="group" aria-label="Arama kipi">
          {MODES.map((item) => (
            <button
              key={item.id}
              type="button"
              title={item.hint}
              className={`kitap-mode ${mode === item.id ? "selected" : ""}`}
              onClick={() => setMode(item.id)}
            >
              {item.label}
            </button>
          ))}
        </div>
      </div>

      <div className="kitap-status">
        {status ? (
          <>
            <span>
              {status.documents} belge önbellekte
              {status.fts_available
                ? ` · tam metin dizini ${status.fts_indexed}/${status.documents}`
                : " · bu SQLite kurulumunda FTS5 yok (LIKE yedeği kullanılır)"}
              {status.embedding_provider ? ` · anlam motoru: ${status.embedding_provider}` : ""}
            </span>
            {status.needs_reindex && (
              <button type="button" className="kitap-reindex" onClick={() => void reindex()} disabled={reindexing}>
                {reindexing ? <LoaderCircle size={14} className="spin" /> : <RefreshCw size={14} />}
                <span>Dizini Güncelle</span>
              </button>
            )}
          </>
        ) : (
          <span>{libraryBusy ? "Kitaplık durumu yükleniyor..." : ""}</span>
        )}
      </div>

      {error && <div className="kitap-error" role="alert">{error}</div>}

      {query.trim() ? (
        search && search.hits.length === 0 ? (
          <div className="empty-analysis kitap-empty">
            <div className="empty-art"><FolderSearch size={22} /></div>
            <strong>"{search.query}" için sonuç bulunamadı</strong>
            <span>{activeMode.hint}. Farklı bir kip ya da daha kısa bir anahtar kelime deneyin.</span>
          </div>
        ) : search ? (
          <div className="kitap-hits">
            <div className="kitap-hit-count">
              {search.total} sonuç · kip: {activeMode.label.toLowerCase()}
              {search.engine && search.engine !== "fts" ? ` · motor: ${search.engine}` : ""}
            </div>
            {search.hits.map((hit) => (
              <article key={hit.sha256} className="kitap-hit" onClick={() => onOpenFile(hit.file_path, false)}>
                <div className="kitap-hit-head">
                  <strong>{hit.title || fileName(hit.file_path)}</strong>
                  <span className="kitap-score">{hit.score.toFixed(2)}</span>
                </div>
                <span className="kitap-path">{hit.file_path}</span>
                {hit.snippet && <Snippet text={hit.snippet} />}
                <div className="kitap-hit-actions">
                  <button type="button" onClick={(event) => { event.stopPropagation(); onOpenFile(hit.file_path, false); }}>
                    Aç
                  </button>
                  <button type="button" onClick={(event) => { event.stopPropagation(); onOpenFile(hit.file_path, true); }}>
                    Klasörde Göster
                  </button>
                </div>
              </article>
            ))}
          </div>
        ) : null
      ) : (
        <div className="kitap-list">
          {(library?.documents.length ?? 0) === 0 && !libraryBusy ? (
            <div className="empty-analysis kitap-empty">
              <div className="empty-art"><BookOpen size={22} /></div>
              <strong>Kitaplık henüz boş</strong>
              <span>
                Belgeleri Akıllı Düzenleyici veya Belge Dönüştürücü sekmesinde işleyin; burada kalıcı önbellek ve tam
                metin arama dizini otomatik oluşur.
              </span>
            </div>
          ) : (
            (library?.documents ?? []).map((row) => (
              <div key={row.sha256} className="kitap-row" onClick={() => onOpenFile(row.file_path, false)}>
                <span className="file-badge">{fileName(row.file_path).split(".").at(-1)?.toUpperCase() ?? "?"}</span>
                <div className="kitap-row-main">
                  <strong>{row.title || fileName(row.file_path)}</strong>
                  <span>{row.file_path}</span>
                </div>
                <div className="kitap-row-meta">
                  <span>{formatChars(row.chars)}</span>
                  {row.updated_at && <small>{formatUpdated(row.updated_at)}</small>}
                </div>
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
}
