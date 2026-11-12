import {
  ArrowRight,
  BookCopy,
  CheckCircle2,
  CheckSquare,
  ExternalLink,
  FileOutput,
  FolderOpen,
  LoaderCircle,
  Square,
} from "lucide-react";
import { useEffect, useState } from "react";
import type { DocumentAst } from "../types";

const formats = ["pdf", "docx", "md", "html", "txt"];

export interface ConverterProgressState {
  mode: "convert" | "compile";
  completed: number;
  total: number;
  stage: string;
  path?: string;
}

export interface ConverterOutputSummary {
  mode: "convert" | "compile";
  paths: string[];
}

export function FormatConverterTab({
  documents,
  selected,
  onSelectionChange,
  onConvert,
  onCompile,
  busy,
  converterProgress = null,
  lastOutputs = null,
  onOpenFile,
}: {
  documents: DocumentAst[];
  selected: string[];
  onSelectionChange: (paths: string[]) => void;
  onConvert: (format: string) => void;
  onCompile: (bookTitle: string, bookFormat: "pdf" | "docx") => void;
  busy: boolean;
  converterProgress?: ConverterProgressState | null;
  lastOutputs?: ConverterOutputSummary | null;
  onOpenFile?: (path: string, revealInFolder?: boolean) => void;
}) {
  const [format, setFormat] = useState("pdf");
  const [bookTitle, setBookTitle] = useState("Çalışma Kitabı");
  const [bookFormat, setBookFormat] = useState<"pdf" | "docx">("pdf");
  const [elapsedSec, setElapsedSec] = useState(0);
  const allSelected = documents.length > 0 && selected.length === documents.length;

  useEffect(() => {
    if (!busy) {
      setElapsedSec(0);
      return;
    }
    setElapsedSec(0);
    const interval = window.setInterval(() => {
      setElapsedSec((prev) => prev + 1);
    }, 1000);
    return () => window.clearInterval(interval);
  }, [busy]);

  const toggle = (path: string) => onSelectionChange(
    selected.includes(path) ? selected.filter((item) => item !== path) : [...selected, path],
  );

  const toggleAll = () => onSelectionChange(
    allSelected ? [] : documents.map((document) => document.file_path),
  );

  const isConverting = busy && (!converterProgress || converterProgress.mode === "convert");
  const isCompiling = busy && converterProgress?.mode === "compile";
  // Honest bar: reflect exactly what the backend reported, no fake start offset.
  const progressPercent = converterProgress && converterProgress.total > 0
    ? Math.min(100, Math.round((converterProgress.completed / converterProgress.total) * 100))
    : 0;

  return (
    <section className="panel converter-panel">
      <div className="panel-heading">
        <div>
          <h2>Belge Formatı Dönüştürücü</h2>
          <span className="panel-sub">Belgelerinizi tek tek dönüştürün veya birleştirilmiş çalışma kitabı oluşturun</span>
        </div>
        {documents.length > 0 && (
          <div className="converter-toolbar">
            <span className="count-chip">{selected.length} / {documents.length} seçili</span>
            <button type="button" className="button secondary" disabled={busy} onClick={toggleAll}>
              {allSelected ? <Square size={15} /> : <CheckSquare size={15} />}
              {allSelected ? "Seçimi temizle" : "Tümünü seç"}
            </button>
          </div>
        )}
      </div>
      {documents.length === 0 ? <p className="empty-state">Dönüştürmek için önce bir çalışma klasörü tarayın.</p> : (
        <>
          {busy && converterProgress && (
            <div className="converter-live-progress" role="status" aria-live="polite">
              <div className="converter-live-top">
                <div className="converter-live-title">
                  <LoaderCircle size={18} className="spin" />
                  <strong>
                    {converterProgress.mode === "compile"
                      ? "Çalışma Kitabı Derleniyor..."
                      : "Belgeler Dönüştürülüyor..."}
                  </strong>
                </div>
                <div className="converter-live-badges">
                  <span className="converter-step-pill">
                    {converterProgress.completed} / {converterProgress.total} adım ({progressPercent}%)
                  </span>
                  <span className="converter-timer-pill">{elapsedSec} sn</span>
                </div>
              </div>
              <div className="converter-progress-track">
                <div
                  className="converter-progress-fill"
                  style={{ width: `${progressPercent}%` }}
                />
              </div>
              <div className="converter-live-stage">
                <span>{converterProgress.stage}</span>
                <small>Lütfen bekleyin, uygulama arka planda işlemi sürdürüyor.</small>
              </div>
            </div>
          )}

          {!busy && lastOutputs && lastOutputs.paths.length > 0 && (
            <div className="converter-output-card">
              <div className="converter-output-header">
                <CheckCircle2 size={18} className="success-icon" />
                <strong>
                  {lastOutputs.mode === "compile"
                    ? "Çalışma kitabı başarıyla oluşturuldu"
                    : `${lastOutputs.paths.length} belge başarıyla dönüştürüldü`}
                </strong>
              </div>
              <div className="converter-output-list">
                {lastOutputs.paths.slice(0, 5).map((outputPath) => (
                  <div key={outputPath} className="converter-output-row">
                    <span className="converter-output-path" title={outputPath}>{outputPath}</span>
                    {onOpenFile && (
                      <div className="converter-output-actions">
                        <button
                          type="button"
                          className="button secondary sm"
                          onClick={() => onOpenFile(outputPath, false)}
                        >
                          <ExternalLink size={14} /> Dosyayı Aç
                        </button>
                        <button
                          type="button"
                          className="button secondary sm"
                          onClick={() => onOpenFile(outputPath, true)}
                        >
                          <FolderOpen size={14} /> Klasörde Göster
                        </button>
                      </div>
                    )}
                  </div>
                ))}
                {lastOutputs.paths.length > 5 && (
                  <small className="converter-output-more">
                    + {lastOutputs.paths.length - 5} çıktı dosyası daha oluşturuldu
                  </small>
                )}
              </div>
            </div>
          )}

          <div className="document-select-list">
            {documents.map((document) => (
              <label key={document.file_path} className="document-select">
                <input
                  type="checkbox"
                  name="selected-document"
                  disabled={busy}
                  checked={selected.includes(document.file_path)}
                  onChange={() => toggle(document.file_path)}
                />
                <span className="format-tag">{document.extension.replace(".", "").toUpperCase()}</span>
                <span className="document-select-title">{document.title}</span>
                <span className="document-select-path">{document.file_path}</span>
              </label>
            ))}
          </div>
          <div className="convert-actions-grid">
            <div className="convert-controls">
              <span className="control-label">Tekil dönüştürme:</span>
              <select
                name="target-format"
                aria-label="Hedef biçim"
                disabled={busy}
                value={format}
                onChange={(event) => setFormat(event.target.value)}
              >
                {formats.map((item) => <option key={item} value={item}>{item.toUpperCase()}</option>)}
              </select>
              <ArrowRight size={16} className="muted-icon" />
              <button className="button primary" disabled={busy || selected.length === 0} onClick={() => onConvert(format)}>
                {isConverting ? <LoaderCircle size={16} className="spin" /> : <FileOutput size={16} />}
                {isConverting ? "Dönüştürülüyor..." : "Seçilenleri dönüştür"}
              </button>
            </div>
            <div className="convert-controls">
              <span className="control-label">Çalışma kitabı:</span>
              <input
                name="book-title"
                aria-label="Çalışma kitabı başlığı"
                placeholder="Çalışma kitabı başlığı"
                disabled={busy}
                value={bookTitle}
                onChange={(event) => setBookTitle(event.target.value)}
              />
              <select
                name="book-format"
                aria-label="Çalışma kitabı biçimi"
                disabled={busy}
                value={bookFormat}
                onChange={(event) => setBookFormat(event.target.value as "pdf" | "docx")}
              >
                <option value="pdf">PDF</option>
                <option value="docx">DOCX</option>
              </select>
              <button
                className="button secondary"
                disabled={busy || selected.length === 0}
                onClick={() => onCompile(bookTitle, bookFormat)}
              >
                {isCompiling ? <LoaderCircle size={16} className="spin" /> : <BookCopy size={16} />}
                {isCompiling ? "Kitap oluşturuluyor..." : "Çalışma kitabı oluştur"}
              </button>
            </div>
          </div>
        </>
      )}
    </section>
  );
}
