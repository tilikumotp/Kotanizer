import { BookOpen, FileText, Search } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { fileName } from "../lib/paths";
import type { DocumentAst } from "../types";

export function SpotlightModal({
  open,
  documents,
  clusterByPath,
  initialQuery,
  onClose,
  onSelectDocument,
}: {
  open: boolean;
  documents: DocumentAst[];
  clusterByPath: Map<string, string>;
  initialQuery: string;
  onClose: () => void;
  onSelectDocument: (document: DocumentAst) => void;
}) {
  const [query, setQuery] = useState(initialQuery);

  useEffect(() => {
    setQuery(initialQuery);
  }, [initialQuery, open]);

  const results = useMemo(() => {
    const q = query.trim().toLocaleLowerCase("tr-TR");
    if (!q) {
      return documents.slice(0, 12).map((doc) => ({
        doc,
        badge: "Belge",
        snippet:
          doc.sections.flatMap((s) => s.paragraphs)[0]?.slice(0, 160) ?? doc.title,
        score: 1,
      }));
    }
    const matches: { doc: DocumentAst; badge: string; snippet: string; score: number }[] = [];
    for (const doc of documents) {
      let score = 0;
      let badge = "İçerik";
      let snippet = "";

      if (
        doc.title.toLocaleLowerCase("tr-TR").includes(q) ||
        fileName(doc.file_path).toLocaleLowerCase("tr-TR").includes(q)
      ) {
        score += 5;
        badge = "Başlık";
        snippet = doc.title;
      }
      const defHit = doc.defined_terms.find((t) => t.toLocaleLowerCase("tr-TR").includes(q));
      if (defHit) {
        score += 6;
        badge = `Tanım: ${defHit}`;
      }
      const headingHit = doc.headings.find((h) => h.text.toLocaleLowerCase("tr-TR").includes(q));
      if (headingHit) {
        score += 4;
        if (badge === "İçerik") badge = `Başlık (s. ${headingHit.page})`;
        snippet = headingHit.text;
      }
      const paraHit = doc.sections
        .flatMap((s) => s.paragraphs)
        .find((p) => p.toLocaleLowerCase("tr-TR").includes(q));
      if (paraHit) {
        score += 3;
        const pos = paraHit.toLocaleLowerCase("tr-TR").indexOf(q);
        const start = Math.max(0, pos - 45);
        snippet = (start > 0 ? "..." : "") + paraHit.slice(start, pos + 115) + "...";
      } else if (!snippet) {
        snippet = doc.sections.flatMap((s) => s.paragraphs)[0]?.slice(0, 150) ?? doc.file_path;
      }

      if (score > 0) {
        matches.push({ doc, badge, snippet, score });
      }
    }
    return matches.sort((a, b) => b.score - a.score).slice(0, 20);
  }, [documents, query]);

  if (!open) return null;

  return (
    <div className="drawer-backdrop spotlight-backdrop" onClick={onClose} role="presentation">
      <div
        className="spotlight-modal"
        role="dialog"
        aria-label="Belgeler arası kavram ve içerik arama"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="spotlight-input-bar">
          <Search size={18} className="spotlight-icon" />
          <input
            autoFocus
            type="search"
            name="spotlight-query"
            aria-label="Kavram, tanım veya ders içeriği ara"
            placeholder="Tüm belgelerde kavram, tanım, başlık veya içerik ara... (örn. entropi, regresyon)"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Escape") onClose();
              if (event.key === "Enter" && results[0]) {
                onSelectDocument(results[0].doc);
                onClose();
              }
            }}
          />
          <kbd className="spotlight-kbd">ESC</kbd>
        </div>

        <div className="spotlight-results">
          {documents.length === 0 ? (
            <p className="empty-state">Arama yapmak için önce bir klasör tarayın.</p>
          ) : results.length === 0 ? (
            <p className="empty-state">&ldquo;{query}&rdquo; ile eşleşen kavram veya belge bulunamadı.</p>
          ) : (
            results.map(({ doc, badge, snippet }) => {
              const cluster = clusterByPath.get(doc.file_path);
              return (
                <button
                  key={doc.file_path}
                  type="button"
                  className="spotlight-result-row"
                  onClick={() => {
                    onSelectDocument(doc);
                    onClose();
                  }}
                >
                  <div className="spotlight-result-top">
                    <span className="spotlight-doc-name">
                      <FileText size={14} /> {fileName(doc.file_path)}
                    </span>
                    <div className="spotlight-badges">
                      <span className="spotlight-match-badge">{badge}</span>
                      {cluster && <span className="count-chip">{cluster}</span>}
                    </div>
                  </div>
                  <p className="spotlight-snippet">{snippet}</p>
                </button>
              );
            })
          )}
        </div>
        <div className="spotlight-footer">
          <span>
            <BookOpen size={13} /> {documents.length} taranan belge içinde anlık AST & kavram araması
          </span>
          <span>Açmak için tıklayın veya Enter&apos;a basın</span>
        </div>
      </div>
    </div>
  );
}
