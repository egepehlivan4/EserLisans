import { Navigate, useLocation } from 'react-router';
import type { ReactNode } from 'react';
import { useAuth } from '../context/AuthContext';
import type { UserRole } from '../types';

interface ProtectedRouteProps {
  allowedRoles: UserRole[];
  children: ReactNode;
}

export function getHomeRouteByRole(role: UserRole): string {
  switch (role) {
    case 'publisher_staff':
      return '/publisher';
    case 'author':
      return '/author';
    case 'licensee':
      return '/buyer';
    case 'admin':
      return '/admin';
  }
}

export function ProtectedRoute({ allowedRoles, children }: ProtectedRouteProps) {
  const { user, loading } = useAuth();
  const location = useLocation();

  if (loading) {
    return (
      <div style={{ padding: '2rem', textAlign: 'center' }}>
        Oturum kontrol ediliyor...
      </div>
    );
  }

  if (!user) {
    // E-postadaki bağlantı (ör. /buyer?sozlesme=12) girişten sonra korunur
    return (
      <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />
    );
  }

  if (!allowedRoles.includes(user.role)) {
    return <Navigate to={getHomeRouteByRole(user.role)} replace />;
  }

  return <>{children}</>;
}