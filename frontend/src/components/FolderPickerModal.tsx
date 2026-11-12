import {
  ArrowUp,
  Check,
  FileText,
  Folder,
  FolderOpen,
  HardDrive,
  LoaderCircle,
  Search,
  X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "../services/api";
import type { BrowseFoldersResponse } from "../types";

interface Props {
  open: boolean;
  initialPath: string;
  onClose: () => void;
  onSelect: (path: string) => void;
}

export function FolderPickerModal({ open, initialPath, onClose, onSelect }: Props) {
  const [data, setData] = useState<BrowseFoldersResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState("");
  const [manualPath, setManualPath] = useState("");

  const loadFolder = useCallback(async (targetPath?: string) => {
    setLoading(true);
    setError(null);
    try {
      const response = await api.browseFolders(targetPath);
      setData(response);
      setManualPath(response.current_path);
      setFilter("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Klasör listesi alınamadı.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (open) {
      void loadFolder(initialPath || undefined);
    }
  }, [open, initialPath, loadFolder]);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  const filteredFolders = useMemo(() => {
    if (!data) return [];
    const q = filter.trim().toLocaleLowerCase("tr-TR");
    if (!q) return data.folders;
    return data.folders.filter((item) => item.name.toLocaleLowerCase("tr-TR").includes(q));
  }, [data, filter]);

  if (!open) return null;

  const currentPath = data?.current_path ?? manualPath;

  return (
    <div className="drawer-backdrop spotlight-backdrop" onClick={onClose} role="presentation">
      <div
        className="spotlight-modal"
        style={{ maxWidth: 820, width: "94vw" }}
        role="dialog"
        aria-label="Çalışma Klasörü Seçin"
        onClick={(event) => event.stopPropagation()}
      >
        {/* Header */}
        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            padding: "16px 20px",
            borderBottom: "1px solid var(--border-subtle, #e2e8f0)",
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <FolderOpen size={20} style={{ color: "var(--accent-primary, #2f4cdd)" }} />
            <div>
              <strong style={{ fontSize: 16, display: "block", color: "var(--text-primary, #0f172a)" }}>Çalışma Klasörü Seçin</strong>
              <span style={{ fontSize: 12, color: "var(--text-muted, #64748b)" }}>
                Klasörlerin içine girmek için tıklayın, ardından &ldquo;Bu Klasörü Seç&rdquo; butonuna basın.
              </span>
            </div>
          </div>
          <button type="button" className="icon-button" aria-label="Kapat" onClick={onClose}>
            <X size={18} />
          </button>
        </div>

        {/* Path Navigation Bar */}
        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: 8,
            padding: "12px 20px",
            borderBottom: "1px solid var(--border-subtle, #e2e8f0)",
            background: "var(--surface-2, #f8fafc)",
          }}
        >
          <button
            type="button"
            className="button secondary"
            disabled={loading || !data?.parent_path}
            onClick={() => data?.parent_path && void loadFolder(data.parent_path)}
            title="Üst klasöre çık"
            style={{ padding: "0 12px", height: 36 }}
          >
            <ArrowUp size={15} />
            <span>Üst Klasör</span>
          </button>

          <input
            type="text"
            value={manualPath}
            onChange={(event) => setManualPath(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && manualPath.trim()) {
                void loadFolder(manualPath.trim());
              }
            }}
            placeholder="Klasör yolu..."
            aria-label="Geçerli klasör yolu"
            style={{
              flex: 1,
              height: 36,
              padding: "0 12px",
              borderRadius: 8,
              border: "1px solid var(--border-strong, #cbd5e1)",
              background: "var(--surface-1, #fff)",
              color: "var(--text-primary, #0f172a)",
              fontSize: 13,
              fontFamily: "Consolas, monospace",
            }}
          />

          <button
            type="button"
            className="button secondary"
            disabled={loading || !manualPath.trim()}
            onClick={() => void loadFolder(manualPath.trim())}
            style={{ padding: "0 12px", height: 36 }}
          >
            Git
          </button>
        </div>

        {/* Main 2-Column Body */}
        <div style={{ display: "grid", gridTemplateColumns: "220px 1fr", height: 390 }}>
          {/* Quick Locations Sidebar */}
          <div
            style={{
              borderRight: "1px solid var(--border-subtle, #e2e8f0)",
              padding: "12px",
              overflowY: "auto",
              display: "flex",
              flexDirection: "column",
              gap: 4,
              background: "var(--surface-2, #f8fafc)",
            }}
          >
            <div className="eyebrow" style={{ padding: "4px 8px 6px", fontSize: 10 }}>
              Hızlı Erişim &amp; Diskler
            </div>
            {data?.quick_locations.map((loc) => {
              const active = loc.path.toLocaleLowerCase() === currentPath.toLocaleLowerCase();
              return (
                <button
                  key={loc.path}
                  type="button"
                  onClick={() => void loadFolder(loc.path)}
                  style={{
                    display: "flex",
                    alignItems: "center",
                    gap: 8,
                    padding: "8px 10px",
                    borderRadius: 8,
                    border: 0,
                    background: active ? "var(--accent-bg, #e8edff)" : "transparent",
                    color: active ? "var(--accent-primary, #2f4cdd)" : "var(--text-primary, #334155)",
                    fontWeight: active ? 600 : 400,
                    fontSize: 13,
                    textAlign: "left",
                  }}
                  className="fp-quick"
                >
                  {loc.kind === "drive" ? <HardDrive size={15} /> : <Folder size={15} />}
                  <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                    {loc.label}
                  </span>
                </button>
              );
            })}
          </div>

          {/* Subfolders List */}
          <div style={{ display: "flex", flexDirection: "column", height: "100%", overflow: "hidden" }}>
            {/* Filter Bar */}
            <div
              style={{
                display: "flex",
                alignItems: "center",
                gap: 8,
                padding: "8px 14px",
                borderBottom: "1px solid var(--border-subtle, #f1f5f9)",
              }}
            >
              <Search size={14} style={{ color: "var(--text-muted, #64748b)" }} />
              <input
                type="search"
                value={filter}
                onChange={(event) => setFilter(event.target.value)}
                placeholder="Bu klasördeki alt klasörleri filtrele..."
                style={{
                  flex: 1,
                  border: 0,
                  outline: "none",
                  background: "transparent",
                  fontSize: 13,
                }}
              />
              {data && (
                <span className="count-chip" style={{ fontSize: 11 }}>
                  Bu dizinde {data.current_doc_count} belge
                </span>
              )}
            </div>

            {/* Folder Items */}
            <div style={{ flex: 1, overflowY: "auto", padding: "8px 12px" }}>
              {loading ? (
                <div
                  style={{
                    height: "100%",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                    gap: 8,
                    color: "var(--text-muted, #64748b)",
                  }}
                >
                  <LoaderCircle size={18} className="spin" />
                  <span>Klasörler yükleniyor...</span>
                </div>
              ) : error ? (
                <p className="empty-state" style={{ color: "#dc2626" }}>
                  {error}
                </p>
              ) : filteredFolders.length === 0 ? (
                <div
                  style={{
                    height: "100%",
                    display: "flex",
                    flexDirection: "column",
                    alignItems: "center",
                    justifyContent: "center",
                    color: "var(--text-muted, #64748b)",
                    gap: 6,
                    textAlign: "center",
                  }}
                >
                  <FolderOpen size={26} style={{ opacity: 0.5 }} />
                  <strong style={{ fontSize: 13 }}>Alt klasör bulunmuyor</strong>
                  <span style={{ fontSize: 12 }}>
                    Doğrudan alttaki &ldquo;Bu Klasörü Seç ve Tara&rdquo; butonuna tıklayabilirsiniz.
                  </span>
                </div>
              ) : (
                <div style={{ display: "grid", gap: 4 }}>
                  {filteredFolders.map((folder) => (
                    <div
                      key={folder.path}
                      className="fp-row"
                      style={{
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "space-between",
                        padding: "8px 10px",
                        borderRadius: 8,
                        border: 0,
                      }}
                    >
                      <button
                        type="button"
                        onClick={() => void loadFolder(folder.path)}
                        style={{
                          flex: 1,
                          display: "flex",
                          alignItems: "center",
                          gap: 10,
                          border: 0,
                          background: "transparent",
                          textAlign: "left",
                          padding: 0,
                          color: "var(--text-primary, #0f172a)",
                          fontWeight: 400,
                        }}
                        title={`${folder.path} klasörünün içine gir`}
                      >
                        <Folder size={17} style={{ color: "var(--text-muted, #64748b)", flexShrink: 0 }} />
                        <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                          {folder.name}
                        </span>
                      </button>

                      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                        {folder.doc_count > 0 && (
                          <span className="count-chip" style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
                            <FileText size={11} /> {folder.doc_count} belge
                          </span>
                        )}
                        <button
                          type="button"
                          className="button secondary"
                          style={{ height: 28, padding: "0 10px", fontSize: 12 }}
                          onClick={() => {
                            onSelect(folder.path);
                            onClose();
                          }}
                        >
                          Seç
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>

        {/* Footer */}
        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 12,
            padding: "14px 20px",
            borderTop: "1px solid var(--border-subtle, #e2e8f0)",
            background: "var(--surface-2, #f8fafc)",
          }}
        >
          <div style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", fontSize: 12 }}>
            <span style={{ color: "var(--text-muted, #64748b)" }}>Seçilecek Klasör: </span>
            <code style={{ fontWeight: 600, color: "var(--text-primary, #0f172a)" }}>{currentPath}</code>
          </div>

          <div style={{ display: "flex", alignItems: "center", gap: 8, flexShrink: 0 }}>
            <button type="button" className="button secondary" onClick={onClose}>
              İptal
            </button>
            <button
              type="button"
              className="button primary"
              disabled={!currentPath.trim()}
              onClick={() => {
                if (currentPath.trim()) {
                  onSelect(currentPath.trim());
                  onClose();
                }
              }}
            >
              <Check size={15} />
              <span>Bu Klasörü Seç ve Tara</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
