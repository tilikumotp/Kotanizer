import {
  AlertTriangle,
  CheckCircle2,
  FileStack,
  FolderSearch,
  Layers3,
  LoaderCircle,
  RefreshCw,
  ScanSearch,
  Search,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { DiffTreePreview } from "./components/DiffTreePreview";
import { FolderPickerModal } from "./components/FolderPickerModal";
import {
  FormatConverterTab,
  type ConverterOutputSummary,
  type ConverterProgressState,
} from "./components/FormatConverterTab";
import { LibraryTab } from "./components/LibraryTab";
import { OrganizerControls } from "./components/OrganizerControls";
import { SpotlightModal } from "./components/QuickLookAndSearch";
import { Sidebar, type ThemeMode, type View } from "./components/Sidebar";
import { TransactionHistory } from "./components/TransactionHistory";
import { WorkspaceDropzone } from "./components/WorkspaceDropzone";
import { api, connectProgress } from "./services/api";
import { duplicateKey, fileName } from "./lib/paths";
import type { Analysis, DocumentAst, DryRunPlan, PlanOperation, TransactionBatch } from "./types";

function cleanName(value: string): string {
  return (
    value
      .replace(/[<>:"/\\|?*]/g, " ")
      // Intentional stripping of filesystem control characters, not input validation.
      // eslint-disable-next-line no-control-regex
      .replace(/[\x00-\x1f]/g, "")
      .trim()
      .replace(/\s+/g, " ")
      .replace(/^[. ]+|[. ]+$/g, "")
      .slice(0, 100) || "Belge"
  );
}

function initialFolder(): string {
  const value = new URLSearchParams(window.location.search).get("path");
  if (!value) return "";
  const cleaned = value.replace(/\//g, "\\");
  if (!/\.(pdf|docx|pptx|md|markdown|txt)$/i.test(cleaned)) return cleaned;
  const parent = cleaned.slice(0, cleaned.lastIndexOf("\\"));
  return /^[A-Z]:$/i.test(parent) ? `${parent}\\` : parent;
}

export default function App() {
  const [activeView, setActiveView] = useState<View>("organizer");
  const [rootFolder, setRootFolder] = useState(initialFolder);
  const [documents, setDocuments] = useState<DocumentAst[]>([]);
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [orderedPaths, setOrderedPaths] = useState<string[]>([]);
  const [pinnedPaths, setPinnedPaths] = useState<string[]>([]);
  const [clusterNames, setClusterNames] = useState<Record<number, string>>({});
  const [assignedGroups, setAssignedGroups] = useState<Record<string, string>>({});
  const [extraGroups, setExtraGroups] = useState<string[]>([]);
  const [duplicatePrimaries, setDuplicatePrimaries] = useState<Record<string, string>>({});
  const [renameFiles, setRenameFiles] = useState(false);
  const [nameTemplate, setNameTemplate] = useState("{order}_{title}");
  const [extensions, setExtensions] = useState("");
  const [includeKeywords, setIncludeKeywords] = useState("");
  const [excludeKeywords, setExcludeKeywords] = useState("");
  const [plan, setPlan] = useState<DryRunPlan | null>(null);
  const [history, setHistory] = useState<TransactionBatch[]>([]);
  const [selected, setSelected] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [folderPickerOpen, setFolderPickerOpen] = useState(false);
  const [busyBatch, setBusyBatch] = useState<string | null>(null);
  const [progress, setProgress] = useState("");
  const [converterProgress, setConverterProgress] = useState<ConverterProgressState | null>(null);
  const [lastOutputs, setLastOutputs] = useState<ConverterOutputSummary | null>(null);
  const [notice, setNotice] = useState<{ kind: "success" | "error"; text: string } | null>(null);
  const [spotlightOpen, setSpotlightOpen] = useState(false);
  const [spotlightQuery, setSpotlightQuery] = useState("");
  const [themeMode, setThemeMode] = useState<ThemeMode>(() =>
    localStorage.getItem("kotanizer_theme") === "slate" ? "slate" : "light",
  );

  useEffect(() => {
    localStorage.setItem("kotanizer_theme", themeMode);
    document.documentElement.dataset.theme = themeMode;
  }, [themeMode]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setSpotlightOpen((prev) => !prev);
      } else if (event.altKey && event.key.toLowerCase() === "t") {
        event.preventDefault();
        setThemeMode((prev) => (prev === "light" ? "slate" : "light"));
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const clusterByPath = useMemo(() => {
    const map = new Map<string, string>();
    if (!analysis) return map;
    for (const cluster of analysis.clusters) {
      const name = clusterNames[cluster.cluster_id] ?? cluster.folder_name;
      for (const path of cluster.document_paths) map.set(path, name);
    }
    return map;
  }, [analysis, clusterNames]);

  // Timestamp when the last compile attempt finished; late WS stage messages
  // arriving after this are ignored instead of spinning forever.
  const compileFinishedAt = useRef(0);
  const refreshHistory = useCallback(async () => {
    try {
      setHistory(await api.history());
    } catch (error) {
      setNotice({ kind: "error", text: error instanceof Error ? error.message : "İşlem geçmişi alınamadı." });
    }
  }, []);

  useEffect(() => {
    void refreshHistory();
    const progressConnection = connectProgress((message) => {
      if (message.type === "scan_progress") {
        const currentFile = message.path ? ` · ${String(message.path).split(/[\\/]/).at(-1)}` : "";
        setProgress(`Belgeler taranıyor: ${message.completed ?? 0}/${message.total ?? 0}${currentFile}`);
      } else if (message.type === "analysis_progress") {
        const currentFile = message.path ? ` · ${String(message.path).split(/[\\/]/).at(-1)}` : "";
        setProgress(`İçerik ve ön koşullar analiz ediliyor: ${message.completed ?? 0}/${message.total ?? 0}${currentFile}`);
      } else if (message.type === "convert_progress") {
        const completed = Number(message.completed ?? 0);
        const total = Number(message.total ?? 1);
        const stage = String(message.stage ?? `Belgeler dönüştürülüyor: ${completed}/${total}`);
        setProgress(stage);
        setConverterProgress({
          mode: "convert",
          completed,
          total,
          stage,
          path: message.path ? String(message.path) : undefined,
        });
      } else if (message.type === "compile_progress") {
        // Stage messages that arrive after the HTTP call resolved are stale;
        // accepting them leaves a finished task spinning forever.
        if (compileFinishedAt.current) return;
        const completed = Number(message.completed ?? 0);
        const total = Number(message.total ?? 1);
        const stage = String(message.stage ?? `Çalışma kitabı hazırlanıyor: ${completed}/${total}`);
        setProgress(stage);
        setConverterProgress({
          mode: "compile",
          completed,
          total,
          stage,
          path: message.path ? String(message.path) : undefined,
        });
      } else if (message.type === "scan_error") {
        setNotice({ kind: "error", text: `${message.path}: ${message.message}` });
      } else if (message.type === "socket_reconnecting") {
        setProgress(`Gerçek zamanlı bağlantı kuruluyor, ${message.delay ?? 1} sn içinde yeniden denenecek...`);
      } else if (
        message.type === "scan_complete"
        || message.type === "analysis_complete"
        || message.type === "conversion_complete"
      ) {
        setProgress("");
      } else if (message.type === "transaction") {
        setPlan(null);
        void refreshHistory();
      }
    });
    return () => progressConnection.close();
  }, [refreshHistory]);

  useEffect(() => {
    if (initialFolder()) void scanFolder(initialFolder());
    // The context-menu path is processed once when the app opens.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const scanFolder = async (folder = rootFolder) => {
    if (!folder.trim()) return;
    setBusy(true);
    setNotice(null);
    setProgress("Klasör taraması başlatılıyor...");
    setAnalysis(null);
    setPlan(null);
    try {
      const parsed = await api.scan(folder.trim());
      const nextDocuments = parsed.map((entry) => entry.document);
      setDocuments(nextDocuments);
      setSelected(nextDocuments.map((document) => document.file_path));
      setOrderedPaths([]);
      setPinnedPaths([]);
      setClusterNames({});
      setAssignedGroups({});
      setExtraGroups([]);
      setDuplicatePrimaries({});
      setRootFolder(folder.trim());
      setActiveView("organizer");
      setProgress("");
      setNotice({ kind: "success", text: `${nextDocuments.length} belge güvenli biçimde tarandı.` });
    } catch (error) {
      setProgress("");
      setNotice({ kind: "error", text: error instanceof Error ? error.message : "Klasör taranamadı." });
    } finally {
      setBusy(false);
    }
  };

  const browseFolder = () => {
    if (busy) return;
    setNotice(null);
    setFolderPickerOpen(true);
  };

  const runAnalysis = async () => {
    if (!rootFolder.trim()) return;
    setBusy(true);
    setNotice(null);
    setProgress("Belge içeriği ve anlam ilişkileri analiz ediliyor...");
    try {
      const result = await api.analyze(rootFolder.trim());
      setAnalysis(result);
      setOrderedPaths(result.ordered_paths);
      setClusterNames(Object.fromEntries(result.clusters.map((cluster) => [cluster.cluster_id, cluster.folder_name])));
      setAssignedGroups({});
      setExtraGroups([]);
      setDuplicatePrimaries(Object.fromEntries(
        result.duplicates.map((duplicate) => [
          duplicateKey(duplicate.first_path, duplicate.second_path),
          duplicate.recommended_primary,
        ]),
      ));
      setProgress("");
      setNotice({
        kind: "success",
        text: `${result.clusters.length} konu grubu, ${result.ordered_paths.length} sıralı belge ve ${result.gaps.length} olası müfredat boşluğu bulundu.`,
      });
    } catch (error) {
      setProgress("");
      setNotice({ kind: "error", text: error instanceof Error ? error.message : "Analiz tamamlanamadı." });
    } finally {
      setBusy(false);
    }
  };

  const operations = useMemo<PlanOperation[]>(() => {
    if (!analysis) return [];
    const documentsByPath = new Map(documents.map((document) => [document.file_path, document]));
    const clusterByPath = new Map<string, string>();
    const reasonByPath = new Map<string, string>();
    for (const cluster of analysis.clusters) {
      for (const path of cluster.document_paths) {
        clusterByPath.set(path, cleanName(clusterNames[cluster.cluster_id] ?? cluster.folder_name));
        const r = cluster.reasons?.[path];
        if (r) reasonByPath.set(path, r);
      }
    }
    const archiveByPath = new Map<string, string>();
    for (const duplicate of analysis.duplicates) {
      const primary = duplicatePrimaries[duplicateKey(duplicate.first_path, duplicate.second_path)]
        ?? duplicate.recommended_primary;
      const redundant = primary === duplicate.first_path ? duplicate.second_path : duplicate.first_path;
      const redundantName = fileName(redundant);
      const parent = redundant.slice(0, redundant.length - redundantName.length).replace(/[\\/]$/, "");
      archiveByPath.set(redundant, `${parent}\\_Arsiv_Kopyalar\\${redundantName}`);
    }
    const allowedExtensions = extensions.split(",").map((extension) =>
      extension.trim().replace(/^\./, "").toLocaleLowerCase(),
    ).filter(Boolean);
    const requiredKeywords = includeKeywords.split(",").map((keyword) => keyword.trim().toLocaleLowerCase()).filter(Boolean);
    const forbiddenKeywords = excludeKeywords.split(",").map((keyword) => keyword.trim().toLocaleLowerCase()).filter(Boolean);
    const usedDestinations = new Set<string>();
    const folderOrderCounts = new Map<string, number>();
    return orderedPaths.flatMap((path) => {
      const document = documentsByPath.get(path);
      if (!document) return [];
      if (pinnedPaths.includes(path)) return [];
      if (allowedExtensions.length && !allowedExtensions.includes(document.extension.replace(/^\./, "").toLocaleLowerCase())) return [];
      if (requiredKeywords.length || forbiddenKeywords.length) {
        const searchableText = [
          path,
          document.title,
          ...document.headings.map((heading) => heading.text),
          ...document.sections.flatMap((section) => section.paragraphs),
        ].join(" ").toLocaleLowerCase();
        if (requiredKeywords.length && !requiredKeywords.some((keyword) => searchableText.includes(keyword))) return [];
        if (forbiddenKeywords.some((keyword) => searchableText.includes(keyword))) return [];
      }
      const archived = archiveByPath.get(path);
      const extension = document.extension;
      const folder = cleanName(assignedGroups[path] ?? clusterByPath.get(path) ?? "Genel_Dokumanlar");
      const destinationDir = `${rootFolder}\\${folder}`;
      const folderKey = folder.toLocaleLowerCase();
      const orderNumber = archived ? 0 : (folderOrderCounts.get(folderKey) ?? 0) + 1;
      if (!archived) folderOrderCounts.set(folderKey, orderNumber);
      const originalFileName = fileName(path);
      let filename = originalFileName;
      if (renameFiles) {
        const extIndex = originalFileName.lastIndexOf(".");
        const stem = extIndex > 0 ? originalFileName.slice(0, extIndex) : originalFileName;
        const titleOrStem = document.title && document.title.length > 2 ? document.title : stem;
        const formatted = nameTemplate
          .replace(/\{order\}/gi, String(orderNumber).padStart(2, "0"))
          .replace(/\{title\}/gi, titleOrStem);
        filename = `${cleanName(formatted)}${extension}`;
      }
      const proposed = archived ?? `${destinationDir}\\${filename}`;
      let destination = proposed;
      let suffix = 2;
      while (usedDestinations.has(destination.toLocaleLowerCase())) {
        const dot = proposed.lastIndexOf(".");
        destination = dot > proposed.lastIndexOf("\\")
          ? `${proposed.slice(0, dot)}_${suffix}${proposed.slice(dot)}`
          : `${proposed}_${suffix}`;
        suffix += 1;
      }
      usedDestinations.add(destination.toLocaleLowerCase());
      if (destination.toLocaleLowerCase() === path.toLocaleLowerCase()) return [];
      return [{
        original_path: path,
        new_path: destination,
        op_type: "move" as const,
        file_hash: document.sha256_hash,
        reason: archived
          ? "Anlamsal kopya arşivi"
          : (reasonByPath.get(path) || `${folder} konu grubu`),
      }];
    });
  }, [
    analysis,
    assignedGroups,
    clusterNames,
    documents,
    duplicatePrimaries,
    excludeKeywords,
    extensions,
    includeKeywords,
    nameTemplate,
    orderedPaths,
    pinnedPaths,
    renameFiles,
    rootFolder,
  ]);

  const preparePreview = async () => {
    if (!analysis) {
      await runAnalysis();
      return;
    }
    if (!operations.length) {
      setNotice({ kind: "success", text: "Uygulanacak yeni bir taşıma veya yeniden adlandırma yok." });
      return;
    }
    setBusy(true);
    try {
      const result = await api.plan(rootFolder, operations);
      setPlan(result);
      await refreshHistory();
      setNotice(null);
    } catch (error) {
      setNotice({ kind: "error", text: error instanceof Error ? error.message : "Önizleme hazırlanamadı." });
    } finally {
      setBusy(false);
    }
  };

  const applyPlan = async (excludedPaths: string[]) => {
    if (!plan) return;
    const operationCount = plan.operations.length - excludedPaths.length;
    const confirmed = await api.confirm(
      `${operationCount} dosya taşınacak. İşlem daha sonra geçmişten geri alınabilir. Devam edilsin mi?`,
      "Taşıma planını uygula",
    );
    if (!confirmed) return;
    setBusy(true);
    try {
      await api.execute(plan.batch_id, excludedPaths);
      setPlan(null);
      setNotice({ kind: "success", text: "Dosyalar düzenlendi. İşlem geçmişinden tek tıkla geri alabilirsiniz." });
      await refreshHistory();
      await scanFolder(rootFolder);
    } catch (error) {
      setNotice({ kind: "error", text: error instanceof Error ? error.message : "Dosya işlemi tamamlanamadı." });
    } finally {
      setBusy(false);
    }
  };

  const convert = async (format: string) => {
    if (!selected.length) return;
    setBusy(true);
    setNotice(null);
    setLastOutputs(null);
    const initialStage = `${selected.length} belge ${format.toUpperCase()} biçimine dönüştürülüyor...`;
    setProgress(initialStage);
    setConverterProgress({
      mode: "convert",
      completed: 0,
      total: selected.length,
      stage: initialStage,
    });
    try {
      const result = await api.convert(selected, format);
      setLastOutputs({ mode: "convert", paths: result.converted_paths });
      setNotice({ kind: "success", text: `${result.converted_paths.length} çıktı oluşturuldu.` });
      await refreshHistory();
    } catch (error) {
      setNotice({ kind: "error", text: error instanceof Error ? error.message : "Dönüştürme başarısız." });
    } finally {
      setProgress("");
      setConverterProgress(null);
      setBusy(false);
    }
  };

  const compile = async (bookTitle: string, bookFormat: "pdf" | "docx") => {
    if (!selected.length) return;
    const orderMap = new Map(orderedPaths.map((path, index) => [path, index]));
    const orderedSelection = [...selected].sort(
      (first, second) => (orderMap.get(first) ?? Number.MAX_SAFE_INTEGER) - (orderMap.get(second) ?? Number.MAX_SAFE_INTEGER),
    );
    const safeBookFile = cleanName(bookTitle || "Calisma_Kitabi");
    const firstPath = orderedSelection[0];
    const fallbackDir = firstPath.slice(0, Math.max(firstPath.lastIndexOf("\\"), firstPath.lastIndexOf("/")));
    const baseFolder = (rootFolder.trim() || fallbackDir).replace(/[\\/]$/, "");
    const output = `${baseFolder}\\${safeBookFile}.${bookFormat}`;
    const initialStage = `${orderedSelection.length} belgeden "${bookTitle.trim() || "Çalışma Kitabı"}" (${bookFormat.toUpperCase()}) derleniyor...`;
    setBusy(true);
    setNotice(null);
    setLastOutputs(null);
    setProgress(initialStage);
    setConverterProgress({
      mode: "compile",
      completed: 0,
      total: Math.max(1, orderedSelection.length * 2),
      stage: initialStage,
    });
    compileFinishedAt.current = 0;
    try {
      const result = await api.compile(orderedSelection, output, bookTitle.trim() || "Çalışma Kitabı");
      setLastOutputs({ mode: "compile", paths: [result.output_path] });
      setNotice({ kind: "success", text: `Çalışma kitabı oluşturuldu: ${result.output_path}` });
      await refreshHistory();
    } catch (error) {
      setNotice({ kind: "error", text: error instanceof Error ? error.message : "Çalışma kitabı derlenemedi." });
    } finally {
      compileFinishedAt.current = Date.now();
      setProgress("");
      setConverterProgress(null);
      setBusy(false);
    }
  };

  const openOutputFile = async (path: string, revealInFolder = false) => {
    try {
      await api.openFile(path, revealInFolder);
    } catch (error) {
      setNotice({ kind: "error", text: error instanceof Error ? error.message : "Dosya açılamadı." });
    }
  };

  const rollback = async (batchId: string) => {
    const confirmed = await api.confirm(
      "Bu işlemdeki dosyalar özgün konumlarına taşınacak. Geri alınsın mı?",
      "İşlemi geri al",
    );
    if (!confirmed) return;
    setBusyBatch(batchId);
    try {
      await api.rollback(batchId);
      setNotice({ kind: "success", text: "Dosya işlemi geri alındı." });
      await refreshHistory();
      if (rootFolder) await scanFolder(rootFolder);
    } catch (error) {
      setNotice({ kind: "error", text: error instanceof Error ? error.message : "Geri alma işlemi başarısız." });
    } finally {
      setBusyBatch(null);
    }
  };

  const pageTitles: Record<View, string> = {
    organizer: "Akıllı Düzenleyici",
    converter: "Belge Dönüştürücü",
    library: "Kitaplık",
    history: "İşlem Geçmişi",
  };

  const moveDocument = (path: string, direction: -1 | 1) => {
    setOrderedPaths((current) => {
      const index = current.indexOf(path);
      if (index < 0 || pinnedPaths.includes(path)) return current;
      let nextIndex = index + direction;
      while (nextIndex >= 0 && nextIndex < current.length && pinnedPaths.includes(current[nextIndex])) {
        nextIndex += direction;
      }
      if (nextIndex < 0 || nextIndex >= current.length) return current;
      const next = [...current];
      [next[index], next[nextIndex]] = [next[nextIndex], next[index]];
      return next;
    });
  };

  return (
    <div className="app-shell">
      <Sidebar active={activeView} onChange={setActiveView} theme={themeMode} onThemeChange={setThemeMode} />
      <main className="main-area">
        <header className="topbar">
          <div className="topbar-left">
            <h1 className="page-heading">{pageTitles[activeView]}</h1>
          </div>
          <div className="topbar-right">
            <button
              type="button"
              className="spotlight-trigger-btn"
              title="Belgeler arası kavram ve içerik ara (Ctrl+K)"
              onClick={() => {
                setSpotlightQuery("");
                setSpotlightOpen(true);
              }}
            >
              <Search size={14} />
              <span>Kavram veya belge ara...</span>
              <kbd>Ctrl K</kbd>
            </button>
            <button
              type="button"
              className="icon-button"
              title="Klasörü yeniden tara"
              aria-label="Klasörü yeniden tara"
              onClick={() => void scanFolder()}
              disabled={busy}
            >
              <RefreshCw size={16} className={busy ? "spin" : ""} />
            </button>
          </div>
        </header>
        <div className="content-area">
          {notice && (
            <div className={`notice ${notice.kind}`} role="status">
              {notice.kind === "error" ? <AlertTriangle size={18} /> : <CheckCircle2 size={18} />}
              <span>{notice.text}</span>
              <button aria-label="Bildirimi kapat" onClick={() => setNotice(null)}>×</button>
            </div>
          )}
          {progress && (
            <div className="progress-line" role="status" aria-live="polite" aria-atomic="true">
              <LoaderCircle size={17} className="spin" />
              {progress}
            </div>
          )}

          {activeView === "organizer" && (
            <>
              <WorkspaceDropzone
                path={rootFolder}
                busy={busy}
                onPathChange={setRootFolder}
                onBrowse={browseFolder}
                onScan={() => void scanFolder()}
              />

              {documents.length === 0 ? (
                <div className="empty-analysis organizer-empty-state">
                  <div className="empty-art"><FolderSearch size={22} /></div>
                  <strong>Düzenlemeye başlamak için yukarıdan bir klasör seçin ve tarayın</strong>
                  <span>Kotanizer, klasördeki belgelerinizi inceleyerek konu gruplarını ve sıralı klasör yapısını oluşturur.</span>
                </div>
              ) : !analysis ? (
                <>
                  <div className="stats-row">
                    <div className="stat-card">
                      <div className="stat-icon neutral"><FileStack size={18} /></div>
                      <div><span>Taranan Belge</span><strong>{documents.length}</strong></div>
                    </div>
                    <div className="stat-card">
                      <div className="stat-icon neutral"><Layers3 size={18} /></div>
                      <div><span>Durum</span><strong>Analize Hazır</strong></div>
                    </div>
                  </div>

                  <div className="analysis-action-banner">
                    <div className="banner-text">
                      <h3>Yapay Zeka Analizini Başlatın</h3>
                      <p>{documents.length} belge tarandı. Konu kümelerini ve mantıksal ders sıralamasını oluşturmak için analizi başlatın.</p>
                    </div>
                    <button
                      type="button"
                      className="button primary"
                      disabled={busy}
                      onClick={() => void runAnalysis()}
                    >
                      {busy ? <LoaderCircle size={16} className="spin" /> : <ScanSearch size={16} />}
                      <span>Analizi Başlat</span>
                    </button>
                  </div>

                  <div className="scanned-preview-card panel">
                    <div className="panel-heading">
                      <div>
                        <h2>Taranan Belgeler ({documents.length})</h2>
                        <span className="panel-sub">Analize hazır bulunan yerel dokümanlar</span>
                      </div>
                    </div>
                    <div className="scanned-list">
                      {documents.slice(0, 8).map((doc) => (
                        <div key={doc.file_path} className="scanned-item">
                          <span className="file-badge">{doc.extension.replace(".", "").toUpperCase()}</span>
                          <span className="scanned-title">{doc.title || fileName(doc.file_path)}</span>
                          <span className="scanned-path">{fileName(doc.file_path)}</span>
                        </div>
                      ))}
                      {documents.length > 8 && (
                        <div className="scanned-more">+ {documents.length - 8} belge daha hazır</div>
                      )}
                    </div>
                  </div>
                </>
              ) : (
                <>
                  <div className="stats-row">
                    <div className="stat-card">
                      <div className="stat-icon neutral"><FileStack size={18} /></div>
                      <div><span>Taranan Belge</span><strong>{documents.length}</strong></div>
                    </div>
                    <div className="stat-card">
                      <div className="stat-icon neutral"><Layers3 size={18} /></div>
                      <div><span>Konu Grubu</span><strong>{analysis.clusters.length}</strong></div>
                    </div>
                    <div className="stat-card">
                      <div className="stat-icon neutral"><AlertTriangle size={18} /></div>
                      <div><span>Müfredat Boşluğu</span><strong>{analysis.gaps.length}</strong></div>
                    </div>
                    <div className="stat-card">
                      <div className="stat-icon neutral"><CheckCircle2 size={18} /></div>
                      <div><span>Anlamsal Kopya</span><strong>{analysis.duplicates.length}</strong></div>
                    </div>
                  </div>
                  <OrganizerControls
                    rootFolder={rootFolder}
                    busy={busy}
                    analysis={analysis}
                    documents={documents}
                    operations={operations}
                    orderedPaths={orderedPaths}
                    pinnedPaths={pinnedPaths}
                    clusterNames={clusterNames}
                    assignedGroups={assignedGroups}
                    extraGroups={extraGroups}
                    duplicatePrimaries={duplicatePrimaries}
                    nameTemplate={nameTemplate}
                    extensions={extensions}
                    includeKeywords={includeKeywords}
                    excludeKeywords={excludeKeywords}
                    onMove={moveDocument}
                    onTogglePinned={(path) => setPinnedPaths((current) =>
                      current.includes(path) ? current.filter((item) => item !== path) : [...current, path],
                    )}
                    onClusterNameChange={(clusterId, value) => {
                      setPlan(null);
                      setClusterNames((current) => ({ ...current, [clusterId]: value }));
                    }}
                    onAssignmentChange={(path, group) => {
                      setPlan(null);
                      setAssignedGroups((current) => ({ ...current, [path]: group }));
                    }}
                    onAddGroup={(group) => setExtraGroups((current) =>
                      current.some((item) => item.toLocaleLowerCase() === group.toLocaleLowerCase()) ? current : [...current, group],
                    )}
                    onDuplicatePrimaryChange={(key, primary) => {
                      setPlan(null);
                      setDuplicatePrimaries((current) => ({ ...current, [key]: primary }));
                    }}
                    renameFiles={renameFiles}
                    onRenameFilesChange={(value) => {
                      setPlan(null);
                      setRenameFiles(value);
                    }}
                    onNameTemplateChange={(value) => {
                      setPlan(null);
                      setNameTemplate(value);
                    }}
                    onExtensionsChange={(value) => {
                      setPlan(null);
                      setExtensions(value);
                    }}
                    onIncludeKeywordsChange={(value) => {
                      setPlan(null);
                      setIncludeKeywords(value);
                    }}
                    onExcludeKeywordsChange={(value) => {
                      setPlan(null);
                      setExcludeKeywords(value);
                    }}
                    onPreparePreview={() => void preparePreview()}
                    onOpenFile={(path, reveal) => void openOutputFile(path, reveal)}
                  />
                  {plan && (
                    <DiffTreePreview
                      plan={plan}
                      busy={busy}
                      analysis={analysis}
                      onApply={(excludedPaths) => void applyPlan(excludedPaths)}
                      onCancel={() => setPlan(null)}
                      onOpenFile={(path, reveal) => void openOutputFile(path, reveal)}
                    />
                  )}
                </>
              )}
            </>
          )}

          {activeView === "converter" && (
            <FormatConverterTab
              documents={documents}
              selected={selected}
              onSelectionChange={setSelected}
              onConvert={(format) => void convert(format)}
              onCompile={(title, format) => void compile(title, format)}
              busy={busy}
              converterProgress={converterProgress}
              lastOutputs={lastOutputs}
              onOpenFile={(path, reveal) => void openOutputFile(path, reveal)}
            />
          )}
          {activeView === "library" && (
            <LibraryTab onOpenFile={(path, reveal) => void openOutputFile(path, reveal)} />
          )}
          {activeView === "history" && <TransactionHistory batches={history} busyBatch={busyBatch} onRollback={(id) => void rollback(id)} />}
        </div>
        <SpotlightModal
          open={spotlightOpen}
          documents={documents}
          clusterByPath={clusterByPath}
          initialQuery={spotlightQuery}
          onClose={() => setSpotlightOpen(false)}
          onSelectDocument={(doc) => void openOutputFile(doc.file_path, false)}
        />
        <FolderPickerModal
          open={folderPickerOpen}
          initialPath={rootFolder}
          onClose={() => setFolderPickerOpen(false)}
          onSelect={(selectedPath) => {
            setRootFolder(selectedPath);
            void scanFolder(selectedPath);
          }}
        />
      </main>
    </div>
  );
}
