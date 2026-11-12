import { Check, ChevronDown, ChevronRight, ExternalLink, Folder, FolderCheck, FolderOpen, Search, ShieldCheck } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { fileName } from "../lib/paths";
import type { Analysis, DryRunPlan, PlanOperation } from "../types";

function dirName(path: string): string {
  const index = Math.max(path.lastIndexOf("\\"), path.lastIndexOf("/"));
  return index > 0 ? path.slice(0, index) : path;
}

/** Path relative to the scanned root, so users see "Linux" instead of a long absolute path. */
function relative(path: string, root: string): string {
  const clean = (value: string) => value.replace(/\//g, "\\").replace(/\\+$/, "");
  const p = clean(path);
  const r = clean(root);
  if (p.toLocaleLowerCase() === r.toLocaleLowerCase()) return "Ana klasör";
  if (p.toLocaleLowerCase().startsWith(`${r.toLocaleLowerCase()}\\`)) return p.slice(r.length + 1);
  return p;
}

interface Props {
  plan: DryRunPlan;
  busy: boolean;
  analysis?: Analysis | null;
  onApply: (excludedPaths: string[]) => void;
  onCancel: () => void;
  onOpenFile?: (path: string, reveal?: boolean) => void;
}

export function DiffTreePreview({ plan, busy, analysis, onApply, onCancel, onOpenFile }: Props) {
  const [excluded, setExcluded] = useState<string[]>([]);
  const [query, setQuery] = useState("");
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>({});

  useEffect(() => {
    setExcluded([]);
    setCollapsed({});
    setQuery("");
    requestAnimationFrame(() => {
      document.querySelector(".plan2")?.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  }, [plan.batch_id]);

  const lowConfidence = useMemo(() => {
    const set = new Set<string>();
    for (const cluster of analysis?.clusters ?? []) {
      for (const [path, score] of Object.entries(cluster.confidence ?? {})) {
        if (score < 0.55) set.add(path);
      }
    }
    return set;
  }, [analysis]);

  const groups = useMemo(() => {
    const q = query.trim().toLocaleLowerCase("tr-TR");
    const map = new Map<string, PlanOperation[]>();
    for (const op of plan.operations) {
      const target = relative(dirName(op.new_path), plan.root_folder);
      if (q && !`${fileName(op.original_path)} ${target}`.toLocaleLowerCase("tr-TR").includes(q)) continue;
      map.set(target, [...(map.get(target) ?? []), op]);
    }
    return [...map.entries()].sort((a, b) => a[0].localeCompare(b[0], "tr"));
  }, [plan.operations, plan.root_folder, query]);

  const total = plan.operations.length;
  const active = total - excluded.length;
  const renamed = plan.operations.filter((op) => fileName(op.original_path) !== fileName(op.new_path)).length;

  const toggle = (paths: string[], include: boolean) =>
    setExcluded((current) =>
      include ? current.filter((p) => !paths.includes(p)) : [...new Set([...current, ...paths])],
    );

  return (
    <section className="panel plan2">
      <header className="plan2-head">
        <div>
          <div className="eyebrow">ONAY</div>
          <h2>{active} dosya taşınacak{renamed > 0 ? `, ${renamed} dosyanın adı değişecek` : ""}</h2>
          <p>
            Aşağıdaki listeyi kontrol edin. İstemediğiniz dosyanın işaretini kaldırın, sonra <strong>Uygula</strong>’ya basın.
          </p>
        </div>
        <span className="safe-label">
          <ShieldCheck size={15} /> Henüz hiçbir dosya değişmedi · İşlem geri alınabilir
        </span>
      </header>

      <div className="plan2-tools">
        <label className="plan2-search">
          <Search size={15} />
          <input
            type="search"
            aria-label="Taşınacak dosyalarda ara"
            placeholder="Dosya veya klasör ara…"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
        </label>
        <button type="button" className="button secondary compact-btn" onClick={() => setExcluded([])}>
          Hepsini seç
        </button>
        <button
          type="button"
          className="button secondary compact-btn"
          onClick={() => setExcluded(plan.operations.map((op) => op.original_path))}
        >
          Hiçbirini seçme
        </button>
      </div>

      <div className="plan2-list">
        {groups.length === 0 && <p className="empty-state">Aramayla eşleşen dosya yok.</p>}
        {groups.map(([target, ops]) => {
          const paths = ops.map((op) => op.original_path);
          const selected = paths.filter((p) => !excluded.includes(p)).length;
          const isCollapsed = Boolean(collapsed[target]);
          return (
            <div className="plan2-group" key={target}>
              <div className="plan2-group-head">
                <button
                  type="button"
                  className="plan2-chevron"
                  aria-label={isCollapsed ? "Aç" : "Kapat"}
                  onClick={() => setCollapsed((c) => ({ ...c, [target]: !c[target] }))}
                >
                  {isCollapsed ? <ChevronRight size={16} /> : <ChevronDown size={16} />}
                </button>
                <input
                  type="checkbox"
                  aria-label={`${target} klasörünün tümünü seç`}
                  checked={selected === paths.length}
                  ref={(el) => {
                    if (el) el.indeterminate = selected > 0 && selected < paths.length;
                  }}
                  onChange={(event) => toggle(paths, event.target.checked)}
                />
                <Folder size={16} className="plan2-folder-icon" />
                <strong title={target}>{target}</strong>
                <span className="plan2-count">
                  {selected}/{paths.length} dosya
                </span>
              </div>

              {!isCollapsed &&
                ops.map((op) => {
                  const off = excluded.includes(op.original_path);
                  const newName = fileName(op.new_path);
                  const isRenamed = newName !== fileName(op.original_path);
                  const from = relative(dirName(op.original_path), plan.root_folder);
                  return (
                    <label className={`plan2-row${off ? " off" : ""}`} key={op.original_path}>
                      <input
                        type="checkbox"
                        checked={!off}
                        onChange={(event) => toggle([op.original_path], event.target.checked)}
                      />
                      <span className="plan2-file">
                        <span className="plan2-name" title={fileName(op.original_path)}>
                          {fileName(op.original_path)}
                        </span>
                        {isRenamed && <span className="plan2-renamed">→ {newName}</span>}
                        <small>
                          Şu an: {from} → Hedef: {target}
                          {op.reason ? ` · ${op.reason}` : ""}
                          {lowConfidence.has(op.original_path) && (
                            <span className="plan2-warn"> · Emin değilim, kontrol edin</span>
                          )}
                        </small>
                      </span>
                      {onOpenFile && (
                        <span className="org2-doc-actions">
                          <button
                            type="button"
                            className="button secondary small"
                            title="Dosyayı kendi programında aç"
                            aria-label={`${fileName(op.original_path)} aç`}
                            onClick={(event) => {
                              event.preventDefault();
                              onOpenFile(op.original_path, false);
                            }}
                          >
                            <ExternalLink size={14} /> Aç
                          </button>
                          <button
                            type="button"
                            className="org2-icon"
                            title="Klasörde göster"
                            aria-label={`${fileName(op.original_path)} klasörde göster`}
                            onClick={(event) => {
                              event.preventDefault();
                              onOpenFile(op.original_path, true);
                            }}
                          >
                            <FolderOpen size={15} />
                          </button>
                        </span>
                      )}
                    </label>
                  );
                })}
            </div>
          );
        })}
      </div>

      <footer className="plan2-footer">
        <span>
          <FolderCheck size={15} /> {active} / {total} dosya seçili
        </span>
        <div>
          <button type="button" className="button secondary" onClick={onCancel} disabled={busy}>
            Vazgeç
          </button>
          <button
            type="button"
            className="button primary"
            disabled={busy || active === 0}
            onClick={() => onApply(excluded)}
          >
            <Check size={16} /> {busy ? "Uygulanıyor…" : `${active} dosyayı taşı`}
          </button>
        </div>
      </footer>
    </section>
  );
}
