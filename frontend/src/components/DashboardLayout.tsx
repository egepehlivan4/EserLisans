import type { ReactNode } from 'react';
import { useNavigate } from 'react-router';
import { useAuth } from '../context/AuthContext';
import { ROLE_LABELS } from '../utils/format';

export interface NavItem<K extends string = string> {
  key: K;
  label: ReactNode;
}

interface DashboardLayoutProps<K extends string> {
  title: string;
  // UI-2: her sayfa bir başlık ve tek cümlelik açıklamayla başlar.
  description?: string;
  // UI-1: role göre değişen sol menü
  nav?: NavItem<K>[];
  activeNav?: K;
  onNavigate?: (key: K) => void;
  children: ReactNode;
}

export function DashboardLayout<K extends string>({
  title,
  description,
  nav = [],
  activeNav,
  onNavigate,
  children,
}: DashboardLayoutProps<K>) {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const org = user?.organization;

  // FR-4.1.17: belirteç silinir ve giriş sayfasına dönülür
  const handleLogout = () => {
    logout();
    navigate('/login', { replace: true });
  };

  return (
    <div className="app-shell">
      {/* UI-1: üstte ad, rol ve kurum ya da Yazar ID; 768 pikselden dar ekranda menü sayfanın üstüne geçer */}
      <aside className="side-nav" aria-label="Ana menü">
        <div className="app-brand">EserLisans</div>
        {user && (
          <div className="side-user">
            <strong>
              {user.first_name} {user.last_name}
            </strong>
            <span className="role-badge">{ROLE_LABELS[user.role]}</span>
            {org?.name && <span className="muted-text">{org.name}</span>}
            {user.author_code && (
              <span className="muted-text">
                Yazar ID: <code>{user.author_code}</code>
              </span>
            )}
          </div>
        )}
        {nav.length > 0 && (
          <nav className="side-menu">
            {nav.map((item) => (
              <button
                key={item.key}
                type="button"
                className={`side-link ${item.key === activeNav ? 'active' : ''}`}
                aria-current={item.key === activeNav ? 'page' : undefined}
                onClick={() => onNavigate?.(item.key)}
              >
                {item.label}
              </button>
            ))}
          </nav>
        )}
        <button type="button" className="btn-secondary side-logout" onClick={handleLogout}>
          Çıkış
        </button>
      </aside>

      <main className="dashboard-main">
        <h1 style={{ marginBottom: description ? '0.25rem' : '1rem', fontSize: '1.6rem' }}>{title}</h1>
        {description && (
          <p className="muted-text" style={{ marginBottom: '1rem' }}>
            {description}
          </p>
        )}
        {children}
      </main>
    </div>
  );
}
