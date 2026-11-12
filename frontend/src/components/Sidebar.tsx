import { ArrowLeftRight, BookOpen, History, Layers3, Moon, Sun } from "lucide-react";

export type View = "organizer" | "converter" | "library" | "history";
export type ThemeMode = "light" | "slate";

const items: { id: View; label: string; icon: typeof Layers3 }[] = [
  { id: "organizer", label: "Akıllı Düzenleyici", icon: Layers3 },
  { id: "converter", label: "Belge Dönüştürücü", icon: ArrowLeftRight },
  { id: "library", label: "Kitaplık", icon: BookOpen },
  { id: "history", label: "İşlem Geçmişi", icon: History },
];

function KotanizerLogo() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
      <rect x="3.5" y="3" width="3.5" height="18" rx="1.5" fill="#cbd5e1" />
      <path d="M8.5 13.5 L17.5 4.5 H21 L12.5 15 Z" fill="#94a3b8" />
      <path d="M11 13 L21 21 H17.5 L8.5 14.5 Z" fill="#64748b" />
      <circle cx="10" cy="13.5" r="1.5" fill="#cbd5e1" />
    </svg>
  );
}

export function Sidebar({
  active,
  onChange,
  theme,
  onThemeChange,
}: {
  active: View;
  onChange: (view: View) => void;
  theme: ThemeMode;
  onThemeChange: (mode: ThemeMode) => void;
}) {
  return (
    <aside className="sidebar">
      <div className="brand">
        <div className="brand-mark" title="Kotanizer">
          <KotanizerLogo />
        </div>
        <div className="brand-text">
          <strong className="brand-title">Kotanizer</strong>
          <span className="brand-subtitle">Belge Düzenleyici</span>
        </div>
      </div>

      <nav className="nav-list">
        {items.map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            className={`nav-item ${active === id ? "selected" : ""}`}
            onClick={() => onChange(id)}
          >
            <Icon size={17} strokeWidth={1.8} />
            <span>{label}</span>
          </button>
        ))}
      </nav>

      <div className="sidebar-foot">
        <button
          type="button"
          className="theme-quick-toggle"
          title={theme === "light" ? "Karanlık moda geç (Alt+T)" : "Açık moda geç (Alt+T)"}
          onClick={() => onThemeChange(theme === "light" ? "slate" : "light")}
        >
          {theme === "light" ? <Moon size={15} /> : <Sun size={15} />}
          <span>{theme === "light" ? "Karanlık Mod" : "Açık Mod"}</span>
        </button>
      </div>
    </aside>
  );
}
