import { useState, type FormEvent } from 'react';
import { Link, useLocation, useNavigate } from 'react-router';
import { useAuth } from '../context/AuthContext';
import { getHomeRouteByRole } from '../components/ProtectedRoute';

export function LoginPage() {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const { login, sessionExpired } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError('');
    setSubmitting(true);

    try {
      const loggedUser = await login(email.trim(), password);
      const home = getHomeRouteByRole(loggedUser.role);
      // Yalnızca kullanıcının kendi paneline ait hedefe dönülür (açık yönlendirme yok)
      const from = (location.state as { from?: string } | null)?.from;
      navigate(from && (from === home || from.startsWith(`${home}?`)) ? from : home);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Giriş yapılamadı.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <main className="auth-container">
      <section className="auth-card" aria-labelledby="login-title">
        <h1 id="login-title">EserLisans Giriş</h1>
        <p className="subtitle">
          ISBN Tabanlı Yapay Zekâ Eğitim Lisanslama Platformu
        </p>

        {sessionExpired && !error && (
          <div className="info-box" role="status">
            Oturumunuzun süresi doldu. Devam etmek için yeniden giriş yapın.
          </div>
        )}

        {error && (
          <div className="error-box" role="alert">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit}>
          <div className="form-group">
            <label htmlFor="login-email">E-posta Adresi</label>
            <input
              id="login-email"
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="ornek@kurum.com"
            />
          </div>

          <div className="form-group">
            <label htmlFor="login-password">Şifre</label>
            <input
              id="login-password"
              type="password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••"
            />
          </div>

          <button type="submit" className="btn-primary" disabled={submitting}>
            {submitting ? 'Giriş yapılıyor...' : 'Giriş Yap'}
          </button>
        </form>

        <p className="auth-footer">
          Hesabınız yok mu? <Link to="/register">Hesap Oluştur</Link>
        </p>
      </section>
    </main>
  );
}