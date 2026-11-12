import { CheckCircle2, Clock3, RotateCcw, ShieldAlert } from "lucide-react";
import type { TransactionBatch } from "../types";

const STATUS_LABELS: Record<string, string> = {
  completed: "Tamamlandı",
  rolled_back: "Geri alındı",
  planned: "Önizleme (henüz uygulanmadı)",
  recovery_required: "Kurtarma gerekli",
  rollback_recovery_required: "Geri alma kurtarması gerekli",
};

const OPERATION_LABELS: Record<string, string> = {
  organize: "Belge düzenleme",
  convert: "Dönüştürülen çıktı",
};

function baseName(path?: string): string {
  if (!path) return "";
  return path.split(/[\\/]/).at(-1) ?? path;
}

export function TransactionHistory({
  batches,
  busyBatch,
  onRollback,
}: {
  batches: TransactionBatch[];
  busyBatch: string | null;
  onRollback: (id: string) => void;
}) {
  if (!batches.length) return <section className="panel empty-state">Henüz kayıtlı bir dosya işlemi yok.</section>;
  return (
    <section className="panel">
      <div className="panel-heading">
        <div>
          <h2>İşlem Geçmişi ve Geri Alma</h2>
          <span className="panel-sub">Gerçekleştirilen dosya işlemlerini görüntüleyin ve güvenle geri alın</span>
        </div>
      </div>
      <div className="history-list">
        {batches.map((batch) => {
          const canRollback = batch.status === "completed";
          const Icon = canRollback ? CheckCircle2 : batch.status.includes("required") ? ShieldAlert : Clock3;
          const statusLabel = STATUS_LABELS[batch.status] ?? batch.status;
          const opLabel = OPERATION_LABELS[batch.operation_type] ?? batch.operation_type;
          const sourceFile = baseName(batch.summary_json?.source_path);
          const targetFile = baseName(batch.summary_json?.output_path ?? batch.summary_json?.target_path);
          const subtitle = sourceFile && targetFile
            ? `${sourceFile} → ${targetFile} · ${batch.root_folder}`
            : sourceFile
              ? `${sourceFile} · ${batch.root_folder}`
              : batch.root_folder;
          return (
            <div className="history-row" key={batch.batch_id}>
              <Icon size={20} className={canRollback ? "success-icon" : "muted-icon"} />
              <div className="history-details">
                <strong>{opLabel}</strong>
                <span>{subtitle}</span>
                <small>{new Date(batch.created_at).toLocaleString("tr-TR")} · {statusLabel} · {batch.summary_json?.count ?? 0} dosya</small>
              </div>
              {canRollback && (
                <button className="button danger-outline" disabled={busyBatch === batch.batch_id} onClick={() => onRollback(batch.batch_id)}>
                  <RotateCcw size={15} /> {busyBatch === batch.batch_id ? "Geri alınıyor..." : "Geri al"}
                </button>
              )}
            </div>
          );
        })}
      </div>
    </section>
  );
}
