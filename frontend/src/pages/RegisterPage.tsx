import { useEffect, useState, type FormEvent } from 'react';
import { apiFetch } from '../api/client';
import { Link, useNavigate, useSearchParams } from 'react-router';
import { useAuth } from '../context/AuthContext';
import { getHomeRouteByRole } from '../components/ProtectedRoute';
import type { InvitationInfo, RegisterPayload } from '../types';

type RegisterRole = 'publisher_staff' | 'author' | 'licensee';

export function RegisterPage() {
  const [searchParams] = useSearchParams();
  const initialInvite =
    searchParams.get('invitation_token') ||
    searchParams.get('invite') ||
    searchParams.get('token') ||
    '';
  const [role, setRole] = useState<RegisterRole>('author');
  const [firstName, setFirstName] = useState('');
  const [lastName, setLastName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');

  // Yalnızca Yayınevi Yetkilisi rolü için zorunlu kurum alanları
  const [orgName, setOrgName] = useState('');
  const [taxOrMersis, setTaxOrMersis] = useState('');
  const [corporateEmail, setCorporateEmail] = useState('');

  // Yalnızca Yazar rolü için isteğe bağlı davet kodu
  const [invitationToken, setInvitationToken] = useState(initialInvite);

  // Onamlar
  const [privacyAccepted, setPrivacyAccepted] = useState(false);
  const [pilotConsent, setPilotConsent] = useState(false);

  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  // UC-01 A1: davet bağlantısıyla gelindiyse yayınevi ve eser gösterilir, rol Yazar ve e-posta sabitlenir.
  const [invitation, setInvitation] = useState<InvitationInfo | null>(null);
  useEffect(() => {
    if (!initialInvite) return;
    apiFetch<InvitationInfo>(`/api/auth/invitations/${encodeURIComponent(initialInvite)}`)
      .then((info) => {
        setInvitation(info);
        setRole('author');
        setEmail(info.email);
      })
      .catch((err) => {
        // A2: geçersiz kod — kullanıcı normal kayıtla devam edebilir.
        setInvitationToken('');
        setError(err instanceof Error ? err.message : 'Davet bulunamadı, süresi doldu ya da daha önce kullanıldı.');
      });
  }, [initialInvite]);

  const { register } = useAuth();
  const navigate = useNavigate();

  const isPublisherStaff = role === 'publisher_staff';

  const handleRoleChange = (nextRole: RegisterRole) => {
    if (nextRole === role) return;
    setRole(nextRole);
    setError('');
    setOrgName('');
    setTaxOrMersis('');
    setCorporateEmail('');
    setInvitationToken('');
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError('');

    const trimmedFirstName = firstName.trim();
    const trimmedLastName = lastName.trim();
    const trimmedEmail = email.trim();

    if (!trimmedFirstName || !trimmedLastName) {
      setError('Ad ve soyad alanları zorunludur.');
      return;
    }

    if (!trimmedEmail) {
      setError('Geçerli bir e-posta adresi girmelisiniz.');
      return;
    }

    if (password.length < 8 || password.length > 128) {
      setError('Şifre 8 ile 128 karakter arasında olmalıdır.');
      return;
    }

    if (!privacyAccepted) {
      setError('Devam etmek için KVKK aydınlatma metni onayı zorunludur.');
      return;
    }

    let payload: RegisterPayload;

    if (role === 'publisher_staff') {
      const trimmedOrgName = orgName.trim();
      const trimmedTaxOrMersis = taxOrMersis.trim();
      const trimmedCorporateEmail = corporateEmail.trim();

      if (trimmedOrgName.length < 2 || trimmedOrgName.length > 200) {
        setError('Yayınevi / Kurum Adı 2 ile 200 karakter arasında olmalıdır.');
        return;
      }
      if (trimmedTaxOrMersis.length < 10 || trimmedTaxOrMersis.length > 20) {
        setError('Vergi / MERSİS No 10 ile 20 karakter arasında olmalıdır.');
        return;
      }
      if (!trimmedCorporateEmail) {
        setError('Kurumsal e-posta adresi zorunludur.');
        return;
      }

      payload = {
        email: trimmedEmail,
        password,
        first_name: trimmedFirstName,
        last_name: trimmedLastName,
        role: 'publisher_staff',
        privacy_notice_accepted: privacyAccepted,
        pilot_consent_accepted: pilotConsent,
        organization: {
          name: trimmedOrgName,
          tax_or_mersis_no: trimmedTaxOrMersis,
          corporate_email: trimmedCorporateEmail,
        },
      };
    } else if (role === 'author') {
      const trimmedInvite = invitationToken.trim();
      payload = {
        email: trimmedEmail,
        password,
        first_name: trimmedFirstName,
        last_name: trimmedLastName,
        role: 'author',
        privacy_notice_accepted: privacyAccepted,
        pilot_consent_accepted: pilotConsent,
        ...(trimmedInvite ? { invitation_token: trimmedInvite } : {}),
      };
    } else {
      payload = {
        email: trimmedEmail,
        password,
        first_name: trimmedFirstName,
        last_name: trimmedLastName,
        role: 'licensee',
        privacy_notice_accepted: privacyAccepted,
        pilot_consent_accepted: pilotConsent,
      };
    }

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

        {invitation && (
          <div className="info-box" role="status">
            <strong>{invitation.publisher_name}</strong> sizi <strong>{invitation.work_title}</strong> eserinin
            yazarı olarak EserLisans'a davet etti. Kayıttan sonra eser onay listenize düşer.
          </div>
        )}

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
              disabled={invitation !== null}
              onChange={(e) => handleRoleChange(e.target.value as RegisterRole)}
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
                maxLength={100}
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
                maxLength={100}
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
              readOnly={invitation !== null}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="ornek@kurum.com"
            />
          </div>

          {isPublisherStaff && (
            <>
              <div className="form-group">
                <label htmlFor="reg-org">Yayınevi / Kurum Adı</label>
                <input
                  id="reg-org"
                  type="text"
                  required
                  minLength={2}
                  maxLength={200}
                  value={orgName}
                  onChange={(e) => setOrgName(e.target.value)}
                  placeholder="Örn: Anadolu Akademi Yayınları"
                />
              </div>

              <div className="form-group">
                <label htmlFor="reg-tax">
                  Vergi / MERSİS No (10-20 karakter)
                </label>
                <input
                  id="reg-tax"
                  type="text"
                  required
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
                  required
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
              maxLength={128}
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
            {submitting ? 'Kaydediliyor…' : 'Kayıt Ol'}
          </button>
        </form>

        <p className="auth-footer">
          Zaten hesabınız var mı? <Link to="/login">Giriş Yap</Link>
        </p>
      </section>
    </main>
  );
}