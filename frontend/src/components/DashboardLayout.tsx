import type { ReactNode } from 'react';
import { useAuth } from '../context/AuthContext';
import { ROLE_LABELS } from '../utils/format';

interface DashboardLayoutProps {
  title: string;
  // UI-2: her sayfa bir başlık ve tek cümlelik açıklamayla başlar.
  description?: string;
  children: ReactNode;
}

export function DashboardLayout({ title, description, children }: DashboardLayoutProps) {
  const { user, logout } = useAuth();
  const org = user?.organization;

  return (
    <div>
      <header className="app-header">
        <div className="app-brand">EserLisans</div>
        <div className="header-user">
          <span>
            <strong>
              {user ? `${user.first_name} ${user.last_name}` : ''}
            </strong>
            {org?.name ? ` (${org.name})` : ''}
            {user?.author_code ? ` · Yazar ID: ${user.author_code}` : ''}
          </span>
          {user && <span className="role-badge">{ROLE_LABELS[user.role]}</span>}
          <button type="button" className="btn-secondary" onClick={logout}>
            Çıkış
          </button>
        </div>
      </header>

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
