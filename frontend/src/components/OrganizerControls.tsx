import {
  ArrowDown,
  ArrowUp,
  Bookmark,
  ExternalLink,
  FolderOpen,
  FolderPlus,
  LoaderCircle,
  Search,
  ShieldCheck,
} from "lucide-react";
import { useMemo, useState } from "react";
import { duplicateKey, fileName } from "../lib/paths";
import type { Analysis, DocumentAst, PlanOperation } from "../types";

interface Props {
  rootFolder: string;
  busy: boolean;
  analysis: Analysis;
  documents: DocumentAst[];
  operations: PlanOperation[];
  orderedPaths: string[];
  pinnedPaths: string[];
  clusterNames: Record<number, string>;
  assignedGroups: Record<string, string>;
  extraGroups: string[];
  duplicatePrimaries: Record<string, string>;
  renameFiles: boolean;
  nameTemplate: string;
  extensions: string;
  includeKeywords: string;
  excludeKeywords: string;
  onMove: (path: string, direction: -1 | 1) => void;
  onTogglePinned: (path: string) => void;
  onClusterNameChange: (clusterId: number, name: string) => void;
  onAssignmentChange: (path: string, group: string) => void;
  onAddGroup: (name: string) => void;
  onDuplicatePrimaryChange: (key: string, primary: string) => void;
  onRenameFilesChange: (value: boolean) => void;
  onNameTemplateChange: (value: string) => void;
  onExtensionsChange: (value: string) => void;
  onIncludeKeywordsChange: (value: string) => void;
  onExcludeKeywordsChange: (value: string) => void;
  onPreparePreview: () => void;
  onOpenFile?: (path: string, reveal?: boolean) => void;
}

const PRESET_TEMPLATES = [
  { label: "01_Başlık", value: "{order}_{title}" },
  { label: "01 - Başlık", value: "{order}-{title}" },
  { label: "Sadece Başlık", value: "{title}" },
];

export function OrganizerControls({
  rootFolder,
  busy,
  analysis,
  documents,
  operations,
  orderedPaths,
  pinnedPaths,
  clusterNames,
  assignedGroups,
  extraGroups,
  duplicatePrimaries,
  renameFiles,
  nameTemplate,
  extensions,
  includeKeywords,
  excludeKeywords,
  onMove,
  onTogglePinned,
  onClusterNameChange,
  onAssignmentChange,
  onAddGroup,
  onDuplicatePrimaryChange,
  onRenameFilesChange,
  onNameTemplateChange,
  onExtensionsChange,
  onIncludeKeywordsChange,
  onExcludeKeywordsChange,
  onPreparePreview,
  onOpenFile,
}: Props) {
  const [searchQuery, setSearchQuery] = useState("");
  const [groupFilter, setGroupFilter] = useState("ALL");
  const [onlyMoving, setOnlyMoving] = useState(false);

  const documentByPath = useMemo(() => new Map(documents.map((d) => [d.file_path, d])), [documents]);

  const clusterByPath = useMemo(() => {
    const map = new Map<string, string>();
    for (const cluster of analysis.clusters) {
      const folder = clusterNames[cluster.cluster_id] ?? cluster.folder_name;
      for (const path of cluster.document_paths) map.set(path, folder);
    }
    return map;
  }, [analysis.clusters, clusterNames]);

  const operationBySource = useMemo(() => new Map(operations.map((op) => [op.original_path, op])), [operations]);
  const indexByPath = useMemo(() => new Map(orderedPaths.map((p, i) => [p, i])), [orderedPaths]);
  const pinnedSet = useMemo(() => new Set(pinnedPaths), [pinnedPaths]);

  const groupNames = useMemo(
    () => [...new Set([...clusterByPath.values(), ...extraGroups])],
    [clusterByPath, extraGroups],
  );

  const rootPrefix = rootFolder.replace(/[\\/]+$/, "");
  const relativeDir = (filePath: string): string => {
    const cut = Math.max(filePath.lastIndexOf("\\"), filePath.lastIndexOf("/"));
    const dir = cut > 0 ? filePath.slice(0, cut) : "";
    if (!dir || dir.toLocaleLowerCase() === rootPrefix.toLocaleLowerCase()) return "Ana dizin";
    return dir.toLocaleLowerCase().startsWith(rootPrefix.toLocaleLowerCase())
      ? dir.slice(rootPrefix.length + 1)
      : dir;
  };
  const targetFolder = (op: PlanOperation): string => {
    const relative = op.new_path.slice(rootPrefix.length + 1);
    const cut = Math.max(relative.lastIndexOf("\\"), relative.lastIndexOf("/"));
    return cut > 0 ? relative.slice(0, cut) : relative;
  };

  const filteredPaths = useMemo(() => {
    const query = searchQuery.trim().toLocaleLowerCase("tr-TR");
    return orderedPaths.filter((path) => {
      const document = documentByPath.get(path);
      if (!document) return false;
      const group = assignedGroups[path] ?? clusterByPath.get(path) ?? "Genel_Dokumanlar";
      if (groupFilter !== "ALL" && group !== groupFilter) return false;
      if (onlyMoving && !operationBySource.has(path)) return false;
      if (!query) return true;
      return (
        fileName(path).toLocaleLowerCase("tr-TR").includes(query) ||
        document.title.toLocaleLowerCase("tr-TR").includes(query) ||
        group.toLocaleLowerCase("tr-TR").includes(query)
      );
    });
  }, [assignedGroups, clusterByPath, documentByPath, groupFilter, onlyMoving, operationBySource, orderedPaths, searchQuery]);

  const settled = operations.length === 0;

  return (
    <div className="org2">
      <section className="panel org2-hero">
        <div>
          <h2>{settled ? "Dosyalarınız zaten düzenli" : `${operations.length} dosya yeni klasörlere taşınacak`}</h2>
          <p>
            {settled
              ? "Mevcut klasör yapınıza uymayan bir dosya bulunamadı. Aşağıdan klasörleri yine de değiştirebilirsiniz."
              : "Yapay zeka dosyaları konularına göre grupladı. Aşağıdan kontrol edin, sonra önizlemeye geçin."}
          </p>
          <span className="safe-label">
            <ShieldCheck size={15} /> Onaylamadan hiçbir dosya değişmez
          </span>
        </div>
        <button
          type="button"
          className="button primary org2-cta"
          disabled={busy || settled}
          onClick={onPreparePreview}
        >
          {busy && <LoaderCircle size={16} className="spin" />}
          Önizlemeyi gör ({operations.length})
        </button>
      </section>

      <section className="panel org2-section">
        <div className="org2-section-head">
          <h3>1 · Klasörler</h3>
          <small>İsmi değiştirmek için kutuya yazın. Boş klasör eklemek de mümkün.</small>
        </div>
        <div className="org2-folders">
          {analysis.clusters.map((cluster) => (
            <label className="org2-folder" key={cluster.cluster_id}>
              <input
                aria-label={`Klasör adı: ${cluster.folder_name}`}
                value={clusterNames[cluster.cluster_id] ?? cluster.folder_name}
                onChange={(event) => onClusterNameChange(cluster.cluster_id, event.target.value)}
              />
              <span>{cluster.document_paths.length} belge</span>
            </label>
          ))}
        </div>
        <AddGroupForm onAdd={onAddGroup} />
      </section>

      <section className="panel org2-section">
        <div className="org2-section-head">
          <h3>2 · Belgeler</h3>
          <small>{filteredPaths.length} / {orderedPaths.length} belge gösteriliyor</small>
        </div>

        <div className="org2-toolbar">
          <label className="org2-search">
            <Search size={15} />
            <input
              type="search"
              name="organizer-search"
              aria-label="Belgelerde ara"
              placeholder="Belge veya klasör ara…"
              value={searchQuery}
              onChange={(event) => setSearchQuery(event.target.value)}
            />
          </label>
          <select aria-label="Klasöre göre filtrele" value={groupFilter} onChange={(e) => setGroupFilter(e.target.value)}>
            <option value="ALL">Tüm klasörler</option>
            {groupNames.map((group) => (
              <option key={group} value={group}>{group}</option>
            ))}
          </select>
          <label className="org2-check">
            <input type="checkbox" checked={onlyMoving} onChange={(e) => setOnlyMoving(e.target.checked)} />
            Yalnızca taşınacaklar
          </label>
        </div>

        <div className="org2-docs">
          {filteredPaths.length === 0 ? (
            <p className="empty-state">Eşleşen belge bulunamadı.</p>
          ) : (
            filteredPaths.map((path) => {
              const index = indexByPath.get(path) ?? 0;
              const group = assignedGroups[path] ?? clusterByPath.get(path) ?? "Genel_Dokumanlar";
              const pinned = pinnedSet.has(path);
              const op = operationBySource.get(path);
              return (
                <div className={`org2-doc${pinned ? " pinned" : ""}`} key={path}>
                  <div className="org2-doc-main">
                    <strong
                      title="Dosyayı kendi programında aç"
                      style={onOpenFile ? { cursor: "pointer" } : undefined}
                      onClick={() => onOpenFile?.(path, false)}
                    >
                      {fileName(path)}
                    </strong>
                    <small className={op ? "moving" : "staying"}>
                      {pinned
                        ? "📌 Sabitlendi, yerinde kalır"
                        : op
                          ? `Şu an: ${relativeDir(path)} → Hedef: ${targetFolder(op)}`
                          : `✓ Yerinde kalıyor (${relativeDir(path)})`}
                    </small>
                  </div>
                  <select
                    name={`group-${index}`}
                    aria-label={`Klasör: ${fileName(path)}`}
                    value={group}
                    onChange={(event) => onAssignmentChange(path, event.target.value)}
                  >
                    {!groupNames.includes(group) && <option value={group}>{group}</option>}
                    {groupNames.map((g) => (
                      <option key={g} value={g}>{g}</option>
                    ))}
                  </select>
                  <div className="org2-doc-actions">
                    {onOpenFile && (
                      <>
                        <button
                          type="button"
                          className="button secondary small"
                          title="Dosyayı kendi programında aç"
                          aria-label={`Aç: ${fileName(path)}`}
                          onClick={() => onOpenFile(path, false)}
                        >
                          <ExternalLink size={14} /> Aç
                        </button>
                        <button
                          type="button"
                          className="org2-icon"
                          title="Klasörde göster"
                          aria-label={`Klasörde göster: ${fileName(path)}`}
                          onClick={() => onOpenFile(path, true)}
                        >
                          <FolderOpen size={15} />
                        </button>
                      </>
                    )}
                    <button
                      type="button"
                      className={`org2-icon${pinned ? " active" : ""}`}
                      title={pinned ? "Sabitlemeyi kaldır" : "Yerinde sabitle (taşıma)"}
                      aria-label={pinned ? "Sabitlemeyi kaldır" : "Yerinde sabitle"}
                      onClick={() => onTogglePinned(path)}
                    >
                      <Bookmark size={15} />
                    </button>
                    {renameFiles && (
                      <>
                        <button type="button" className="org2-icon" title="Yukarı al" aria-label="Yukarı al" disabled={pinned || index === 0} onClick={() => onMove(path, -1)}>
                          <ArrowUp size={15} />
                        </button>
                        <button type="button" className="org2-icon" title="Aşağı al" aria-label="Aşağı al" disabled={pinned || index === orderedPaths.length - 1} onClick={() => onMove(path, 1)}>
                          <ArrowDown size={15} />
                        </button>
                      </>
                    )}
                  </div>
                </div>
              );
            })
          )}
        </div>
      </section>

      <details className="panel org2-section org2-advanced">
        <summary>Gelişmiş ayarlar (isteğe bağlı)</summary>

        <label className="org2-check big">
          <input
            type="checkbox"
            name="rename-files-toggle"
            checked={renameFiles}
            onChange={(event) => onRenameFilesChange(event.target.checked)}
          />
          Dosya adlarını da değiştir (varsayılan: adlar korunur)
        </label>
        {renameFiles && (
          <div className="org2-rename">
            <input
              name="name-template"
              value={nameTemplate}
              onChange={(event) => onNameTemplateChange(event.target.value)}
              aria-label="Dosya adı şablonu"
            />
            <div className="template-preset-row">
              {PRESET_TEMPLATES.map((preset) => (
                <button
                  key={preset.value}
                  type="button"
                  className={`template-chip${nameTemplate === preset.value ? " active" : ""}`}
                  onClick={() => onNameTemplateChange(preset.value)}
                >
                  {preset.label}
                </button>
              ))}
            </div>
            <small>
              <code>{"{order}"}</code> klasör içi sıra, <code>{"{title}"}</code> belge başlığı. Sıra için belgelerdeki ok tuşlarını kullanın.
            </small>
          </div>
        )}

        <div className="org2-grid3">
          <label>
            <span>Yalnızca bu uzantılar</span>
            <input name="allowed-extensions" placeholder="pdf, docx, md" value={extensions} onChange={(e) => onExtensionsChange(e.target.value)} />
          </label>
          <label>
            <span>İçinde geçen kelimeler</span>
            <input name="include-keywords" placeholder="algoritma, hafta" value={includeKeywords} onChange={(e) => onIncludeKeywordsChange(e.target.value)} />
          </label>
          <label>
            <span>Hariç tutulacak kelimeler</span>
            <input name="exclude-keywords" placeholder="taslak, eski" value={excludeKeywords} onChange={(e) => onExcludeKeywordsChange(e.target.value)} />
          </label>
        </div>

        {analysis.duplicates.length > 0 && (
          <div className="org2-dups">
            <h4>Benzer belgeler ({analysis.duplicates.length} çift)</h4>
            {analysis.duplicates.map((duplicate) => {
              const key = duplicateKey(duplicate.first_path, duplicate.second_path);
              const primary = duplicatePrimaries[key] ?? duplicate.recommended_primary;
              return (
                <div className="org2-dup" key={key}>
                  <span>%{Math.round(duplicate.similarity * 100)} benzer</span>
                  {[duplicate.first_path, duplicate.second_path].map((path) => (
                    <label key={path}>
                      <input
                        type="radio"
                        name={`duplicate-${key}`}
                        checked={primary === path}
                        onChange={() => onDuplicatePrimaryChange(key, path)}
                      />
                      {fileName(path)} <small>{primary === path ? "sakla" : "arşive taşı"}</small>
                    </label>
                  ))}
                </div>
              );
            })}
          </div>
        )}
      </details>
    </div>
  );
}

function AddGroupForm({ onAdd }: { onAdd: (name: string) => void }) {
  const [value, setValue] = useState("");
  const submit = () => {
    const trimmed = value.trim();
    if (!trimmed) return;
    onAdd(trimmed);
    setValue("");
  };
  return (
    <div className="organizer-add-group">
      <input
        name="new-group-name"
        aria-label="Yeni klasör adı"
        placeholder="Yeni klasör adı…"
        value={value}
        onChange={(event) => setValue(event.target.value)}
        onKeyDown={(event) => event.key === "Enter" && submit()}
      />
      <button type="button" className="button secondary" disabled={!value.trim()} onClick={submit}>
        <FolderPlus size={15} /> Ekle
      </button>
    </div>
  );
}
