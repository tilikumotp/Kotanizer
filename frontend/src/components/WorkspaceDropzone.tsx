import { FolderOpen, FolderSearch, LoaderCircle, ScanSearch } from "lucide-react";

interface Props {
  path: string;
  busy: boolean;
  browsing?: boolean;
  onPathChange: (path: string) => void;
  onBrowse: () => void;
  onScan: () => void;
}

const SUPPORTED_FORMATS = ["PDF", "DOCX", "PPTX", "MD", "TXT"];

export function WorkspaceDropzone({ path, busy, browsing = false, onPathChange, onBrowse, onScan }: Props) {
  return (
    <section className="workspace-card">
      <div className="workspace-header">
        <div className="workspace-icon">
          <FolderSearch size={20} strokeWidth={1.8} />
        </div>
        <div className="workspace-info">
          <h2>Çalışma Klasörü</h2>
          <p>Düzenlemek ve analiz etmek istediğiniz ders veya belge klasörünü seçin.</p>
        </div>
        <div className="format-chips">
          {SUPPORTED_FORMATS.map((fmt) => (
            <span key={fmt} className="format-chip">{fmt}</span>
          ))}
        </div>
      </div>

      <div className="path-row">
        <div className="path-input">
          <FolderOpen size={16} className="path-icon" />
          <input
            name="workspace-path"
            value={path}
            onChange={(event) => onPathChange(event.target.value)}
            onKeyDown={(event) => event.key === "Enter" && onScan()}
            placeholder="Klasör yolu girin veya göz atın..."
            aria-label="Belge klasörü yolu"
          />
        </div>
        <button
          type="button"
          className="button secondary"
          onClick={onBrowse}
          disabled={busy || browsing}
          title="Bilgisayarınızdan klasör seçin"
        >
          {browsing ? <LoaderCircle size={15} className="spinner" /> : <FolderOpen size={15} />}
          <span>{browsing ? "Seçiliyor..." : "Klasör Seç"}</span>
        </button>
        <button
          type="button"
          className="button primary"
          onClick={onScan}
          disabled={busy || !path.trim()}
        >
          <ScanSearch size={15} />
          <span>{busy ? "Taranıyor..." : "Klasörü Tara"}</span>
        </button>
      </div>
    </section>
  );
}
