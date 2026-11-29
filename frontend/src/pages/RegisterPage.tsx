import { useState, type FormEvent } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router';
import { useAuth } from '../context/AuthContext';
import { getHomeRouteByRole } from '../components/ProtectedRoute';
import type { RegisterPayload } from '../types';

type RegisterRole = 'publisher_staff' | 'author' | 'licensee';

export function RegisterPage() {
  const [searchParams] = useSearchParams();
  const initialInvite =
    searchParams.get('invitation_token') ||
    searchParams.get('invite') ||
    searchParams.get('token') ||
    '';
  const [role, setRole] = useState<RegisterRole>(initialInvite ? 'author' : 'author');
  const [firstName, setFirstName] = useState('');
  const [lastName, setLastName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');

  // Kurum alanları (Yayınevi için zorunlu, Lisans Alıcısı için isteğe bağlı)
  const [orgName, setOrgName] = useState('');
  const [taxOrMersis, setTaxOrMersis] = useState('');
  const [corporateEmail, setCorporateEmail] = useState('');

  // Yazar davet kodu
  const [invitationToken, setInvitationToken] = useState(initialInvite);

  // Onamlar
  const [privacyAccepted, setPrivacyAccepted] = useState(false);
  const [pilotConsent, setPilotConsent] = useState(false);

  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const { register } = useAuth();
  const navigate = useNavigate();

  const showOrgFields = role === 'publisher_staff' || role === 'licensee';
  const orgRequired = role === 'publisher_staff';

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError('');

    if (!privacyAccepted) {
      setError('Devam etmek için KVKK aydınlatma metni onayı zorunludur.');
      return;
    }

    const hasAnyOrgField =
      orgName.trim() || taxOrMersis.trim() || corporateEmail.trim();

    if (showOrgFields && hasAnyOrgField && (!orgName.trim() || !taxOrMersis.trim() || !corporateEmail.trim())) {
      setError('Kurum bilgisi girerken tüm kurum alanlarını doldurmalısınız.');
      return;
    }

    const payload: RegisterPayload = {
      email: email.trim(),
      password,
      first_name: firstName.trim(),
      last_name: lastName.trim(),
      role,
      privacy_notice_accepted: privacyAccepted,
      pilot_consent_accepted: pilotConsent,
      organization:
        showOrgFields && (orgRequired || hasAnyOrgField)
          ? {
              name: orgName.trim(),
              tax_or_mersis_no: taxOrMersis.trim(),
              corporate_email: corporateEmail.trim(),
            }
          : null,
      invitation_token:
        role === 'author' && invitationToken.trim()
          ? invitationToken.trim()
          : null,
    };

    setSubmitting(true);
    try {
      const user = await register(payload);
      navigate(getHomeRouteByRole(user.role));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Kayıt işlemi başarısız.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <main className="auth-container">
      <section className="auth-card" aria-labelledby="register-title">
        <h1 id="register-title">Hesap Oluştur</h1>
        <p className="subtitle">
          EserLisans platformuna katılmak için rolünüzü seçin.
        </p>

        <div className="info-box">
          <strong>Pilot Bilgilendirmesi:</strong> Bu sürüm akademik test (MVP)
          ortamıdır. Gerçek ödeme ve hak devri yapılmaz; sözleşmeler örnek
          niteliğindedir.
        </div>

        {error && (
          <div className="error-box" role="alert">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit}>
          <div className="form-group">
            <label htmlFor="reg-role">Kullanıcı Rolü</label>
            <select
              id="reg-role"
              value={role}
              onChange={(e) => setRole(e.target.value as RegisterRole)}
            >
              <option value="author">Yazar</option>
              <option value="publisher_staff">Yayınevi Yetkilisi</option>
              <option value="licensee">Lisans Alıcısı (YZ Geliştiricisi)</option>
            </select>
          </div>

          <div className="form-grid">
            <div className="form-group">
              <label htmlFor="reg-first-name">Ad</label>
              <input
                id="reg-first-name"
                type="text"
                required
                value={firstName}
                onChange={(e) => setFirstName(e.target.value)}
                placeholder="Adınız"
              />
            </div>

            <div className="form-group">
              <label htmlFor="reg-last-name">Soyad</label>
              <input
                id="reg-last-name"
                type="text"
                required
                value={lastName}
                onChange={(e) => setLastName(e.target.value)}
                placeholder="Soyadınız"
              />
            </div>
          </div>

          <div className="form-group">
            <label htmlFor="reg-email">E-posta Adresi</label>
            <input
              id="reg-email"
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="ornek@kurum.com"
            />
          </div>

          {showOrgFields && (
            <>
              <div className="form-group">
                <label htmlFor="reg-org">
                  Kurum / Yayınevi Adı {!orgRequired && '(İsteğe bağlı)'}
                </label>
                <input
                  id="reg-org"
                  type="text"
                  required={orgRequired}
                  minLength={2}
                  value={orgName}
                  onChange={(e) => setOrgName(e.target.value)}
                  placeholder="Örn: Anadolu Akademi Yayınları"
                />
              </div>

              <div className="form-group">
                <label htmlFor="reg-tax">
                  Vergi No / MERSİS No (En az 10 hane)
                </label>
                <input
                  id="reg-tax"
                  type="text"
                  required={orgRequired}
                  minLength={10}
                  maxLength={20}
                  value={taxOrMersis}
                  onChange={(e) => setTaxOrMersis(e.target.value)}
                  placeholder="1234567890"
                />
              </div>

              <div className="form-group">
                <label htmlFor="reg-corp-email">Kurumsal E-posta Adresi</label>
                <input
                  id="reg-corp-email"
                  type="email"
                  required={orgRequired}
                  value={corporateEmail}
                  onChange={(e) => setCorporateEmail(e.target.value)}
                  placeholder="info@yayinevi.com"
                />
              </div>
            </>
          )}

          {role === 'author' && (
            <div className="form-group">
              <label htmlFor="reg-invite">
                Yazar Davet Kodu (Varsa — e-posta ile geldiyse)
              </label>
              <input
                id="reg-invite"
                type="text"
                value={invitationToken}
                onChange={(e) => setInvitationToken(e.target.value)}
                placeholder="İsteğe bağlı"
              />
            </div>
          )}

          <div className="form-group">
            <label htmlFor="reg-password">Şifre (En az 8 karakter)</label>
            <input
              id="reg-password"
              type="password"
              required
              minLength={8}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="En az 8 karakter"
            />
          </div>

          <label className="checkbox-row" htmlFor="reg-kvkk">
            <input
              id="reg-kvkk"
              type="checkbox"
              checked={privacyAccepted}
              onChange={(e) => setPrivacyAccepted(e.target.checked)}
            />
            <span>
              6698 sayılı KVKK Aydınlatma Metni&apos;ni okudum ve onaylıyorum.
              (Zorunlu)
            </span>
          </label>

          <label className="checkbox-row" htmlFor="reg-pilot">
            <input
              id="reg-pilot"
              type="checkbox"
              checked={pilotConsent}
              onChange={(e) => setPilotConsent(e.target.checked)}
            />
            <span>
              Çevrim içi pilot uygulama dijital katılım onamını kabul ediyorum.
            </span>
          </label>

          <button type="submit" className="btn-primary" disabled={submitting}>
            {submitting ? 'Kaydediliyor...' : 'Kayıt Ol'}
          </button>
        </form>

        <p className="auth-footer">
          Zaten hesabınız var mı? <Link to="/login">Giriş Yap</Link>
        </p>
      </section>
    </main>
  );
}