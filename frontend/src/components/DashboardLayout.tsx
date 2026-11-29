import type { ReactNode } from 'react';
import { useAuth } from '../context/AuthContext';
import type { UserRole } from '../types';

const ROLE_LABELS: Record<UserRole, string> = {
  publisher_staff: 'Yayınevi Yetkilisi',
  author: 'Yazar',
  licensee: 'Lisans Alıcısı',
  admin: 'Sistem Yöneticisi',
};

interface DashboardLayoutProps {
  title: string;
  children: ReactNode;
}

export function DashboardLayout({ title, children }: DashboardLayoutProps) {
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
          </span>
          {user && <span className="role-badge">{ROLE_LABELS[user.role]}</span>}
          <button type="button" className="btn-secondary" onClick={logout}>
            Çıkış Yap
          </button>
        </div>
      </header>

      <main className="dashboard-main">
        <h1 style={{ marginBottom: '1rem', fontSize: '1.6rem' }}>{title}</h1>

        {user?.role === 'publisher_staff' && org?.approval_status === 'pending' && (
          <div className="info-box">
            Yayınevi hesabınız henüz Sistem Yöneticisi tarafından onaylanmadı.
            Onay sonrasında ISBN ile eser kaydedebilirsiniz.
          </div>
        )}

        {user?.role === 'publisher_staff' && org?.approval_status === 'rejected' && (
          <div className="error-box" role="alert">
            Yayınevi başvurunuz reddedildi.
            {org.rejection_reason ? ` Gerekçe: ${org.rejection_reason}` : ''}
          </div>
        )}

        {children}
      </main>
    </div>
  );
}