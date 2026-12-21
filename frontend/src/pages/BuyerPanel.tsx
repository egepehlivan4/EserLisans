import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { useSearchParams } from 'react-router';
import { DashboardLayout } from '../components/DashboardLayout';
import { AuditLogSection } from '../components/AuditLogSection';
import { apiFetch } from '../api/client';
import type {
  AiUsageType,
  IntendedUse,
  IyzicoInitializeResponse,
  LicenseRequest,
  Payment,
  PaymentAttemptResponse,
  PaymentConfig,
  PaymentFailureReason,
  PaymentProviderSetting,
  PermissionLevel,
  SimulationScenario,
  UsageReport,
  Work,
} from '../types';
import {
  AI_USAGE_LABELS,
  formatDate,
  formatDateTime,
  formatMoney,
  INTENDED_USE_LABELS,
  PAYMENT_FAILURE_LABELS,
  PERMISSION_LABELS,
  REQUEST_STATUS_META,
} from '../utils/format';

type BuyerTab = 'catalog' | 'requests' | 'usage' | 'audit';

// Yalnızca iyzico'nun ödeme sayfasına yönlendirilir (açık yönlendirme yok)
function isIyzicoPaymentPage(url: string): boolean {
  try {
    const u = new URL(url);
    return (
      u.protocol === 'https:' &&
      u.port === '' &&
      u.hostname.endsWith('.iyzipay.com')
    );
  } catch {
    return false;
  }
}

const IYZICO_REVIEW_MESSAGE =
  'Ödemeniz iyzico tarafından incelemede; sonuçlandığında e-postayla bildirilecek. Lütfen yeniden ödeme yapmayın.';

// Sonucu henüz kesinleşmemiş iyzico ödemesi (sayfa açık ya da incelemede)
function pendingIyzicoPayment(req: LicenseRequest): Payment | undefined {
  return req.payments.find(
    (p) => p.provider === 'iyzico_sandbox' && p.status === 'pending'
  );
}

// Taleplerim satırındaki not: geri tuşuyla dönen ya da incelemede bekleyen alıcıya
function pendingPaymentNote(req: LicenseRequest): string {
  const pending = pendingIyzicoPayment(req);
  if (!pending) return '';
  if (req.status !== 'awaiting_payment') {
    // 7 gün kuralıyla kapanmış talep, sonucu belirsiz ödeme (BR-12)
    return 'Ödemeniz incelemede; kartınızdan tutar çekildiyse iade edilecek ve e-postayla bildirilecek.';
  }
  if (pending.review_flagged_at) return IYZICO_REVIEW_MESSAGE;
  if (pending.page_resumable) {
    return 'Ödeme tamamlanmadı. Kart reddedildiyse aşağıdan aynı iyzico sayfasına dönüp başka bir kartla deneyebilirsiniz.';
  }
  return 'Önceki ödeme denemenizin sonucu birkaç dakika içinde kesinleşecek; ödeme iki kez alınmaz.';
}

function generateIdempotencyKey(requestId: number): string {
  const randomPart =
    typeof crypto !== 'undefined' && 'randomUUID' in crypto
      ? crypto.randomUUID().slice(0, 16)
      : `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
  return `pay-${requestId}-${randomPart}`;
}

export function BuyerPanel() {
  const [activeTab, setActiveTab] = useState<BuyerTab>('catalog');

  // Katalog arama
  const [works, setWorks] = useState<Work[]>([]);
  const [searchQuery, setSearchQuery] = useState('');
  const [permFilter, setPermFilter] = useState<'' | PermissionLevel>('');
  const [loadingCatalog, setLoadingCatalog] = useState(true);

  // Lisans talepleri
  const [requests, setRequests] = useState<LicenseRequest[]>([]);
  const [loadingRequests, setLoadingRequests] = useState(true);

  // Yeni talep modalı
  const [requestModalWork, setRequestModalWork] = useState<Work | null>(null);
  const [intendedUse, setIntendedUse] = useState<IntendedUse>(
    'academic_noncommercial'
  );
  const [purposeDesc, setPurposeDesc] = useState('');
  const [submittingReq, setSubmittingReq] = useState(false);

  // Örnek sözleşme modalı
  const [contractModalReq, setContractModalReq] =
    useState<LicenseRequest | null>(null);
  const [contractChecked, setContractChecked] = useState(false);

  // Ödeme modalı
  const [payModalReq, setPayModalReq] = useState<LicenseRequest | null>(null);
  const [payScenario, setPayScenario] = useState<SimulationScenario>('success');
  const [paying, setPaying] = useState(false);

  // Kullanım beyanı sekmesi
  const [selectedLicenseId, setSelectedLicenseId] = useState<number | null>(
    null
  );
  const [usageList, setUsageList] = useState<UsageReport[]>([]);
  const [usageType, setUsageType] = useState<AiUsageType>('pretraining');
  const [periodStart, setPeriodStart] = useState(() =>
    new Date().toISOString().slice(0, 10)
  );
  const [periodEnd, setPeriodEnd] = useState(() =>
    new Date().toISOString().slice(0, 10)
  );
  const [modelName, setModelName] = useState('');
  const [usageDesc, setUsageDesc] = useState('');
  const [declarationAccepted, setDeclarationAccepted] = useState(false);
  const [submittingUsage, setSubmittingUsage] = useState(false);

  const [error, setError] = useState('');
  const [feedback, setFeedback] = useState('');

  const loadCatalog = useCallback(async () => {
    setLoadingCatalog(true);
    setError('');
    try {
      const params = new URLSearchParams();
      if (searchQuery.trim()) params.set('q', searchQuery.trim());
      if (permFilter) params.set('permission_level', permFilter);
      const qs = params.toString() ? `?${params.toString()}` : '';
      const data = await apiFetch<Work[]>(`/api/works${qs}`);
      setWorks(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Katalog yüklenemedi.');
    } finally {
      setLoadingCatalog(false);
    }
  }, [searchQuery, permFilter]);

  const loadRequests = useCallback(async () => {
    setLoadingRequests(true);
    try {
      const data = await apiFetch<LicenseRequest[]>('/api/license-requests');
      setRequests(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Talepler yüklenemedi.');
    } finally {
      setLoadingRequests(false);
    }
  }, []);

  useEffect(() => {
    loadCatalog();
  }, [loadCatalog]);

  // "Talep onaylandı" e-postasındaki bağlantı: /buyer?sozlesme=<talep no> (Tablo 35)
  const [searchParams, setSearchParams] = useSearchParams();

  // Ödeme sağlayıcısını sunucu belirler (ODEME_SAGLAYICI); okunamazsa simülasyon varsayılır
  const [paymentProvider, setPaymentProvider] =
    useState<PaymentProviderSetting>('simulasyon');
  useEffect(() => {
    apiFetch<PaymentConfig>('/api/payments/config')
      .then((cfg) => setPaymentProvider(cfg.saglayici))
      .catch(() => setPaymentProvider('simulasyon'));
  }, []);

  // iyzico ödeme sayfasından dönüş: /buyer?odeme=basarili|basarisiz|beklemede&talep=<no>&neden=<neden>.
  // URL yalnızca hangi talebe bakılacağını söyler; mesaj talebin sunucudaki gerçek durumundan kurulur.
  const [paymentReturn, setPaymentReturn] = useState<{
    result: string;
    talep: string | null;
    reason: PaymentFailureReason | null;
  } | null>(null);
  useEffect(() => {
    const result = searchParams.get('odeme');
    if (!result) return;
    setPaymentReturn({
      result,
      talep: searchParams.get('talep'),
      reason: searchParams.get('neden') as PaymentFailureReason | null,
    });
    setActiveTab('requests');
    setSearchParams({}, { replace: true });
  }, [searchParams, setSearchParams]);
  useEffect(() => {
    if (!paymentReturn || loadingRequests) return;
    const { result, talep, reason } = paymentReturn;
    setPaymentReturn(null);
    const req = talep ? requests.find((r) => String(r.id) === talep) : undefined;
    if (!req) {
      setFeedback('');
      // Talepler yüklenemediyse o hata korunur
      setError(
        (prev) =>
          prev || "Ödeme sonucu doğrulanamadı. Talebinizin durumunu Taleplerim'den kontrol edin."
      );
      return;
    }
    const ref = ` (Talep #${req.id})`;
    const pending = pendingIyzicoPayment(req);
    if (req.status === 'awaiting_payment' && pending?.review_flagged_at) {
      setError('');
      setFeedback(`${IYZICO_REVIEW_MESSAGE}${ref}`);
    } else if (req.status === 'active') {
      setError('');
      setFeedback(`Ödeme onaylandı${ref}. Lisansınız aktifleşti; lisans numaranız Taleplerim'de.`);
    } else if (req.status === 'awaiting_payment' && result === 'basarisiz') {
      const detail = reason && PAYMENT_FAILURE_LABELS[reason] ? ` ${PAYMENT_FAILURE_LABELS[reason]}` : '';
      setFeedback('');
      setError(`Ödeme alınamadı${ref}.${detail} Talebiniz "Ödeme Bekleniyor" durumunda; yeniden deneyebilirsiniz.`);
    } else if (req.status === 'awaiting_payment') {
      setError('');
      setFeedback(
        `Ödemeniz tamamlanmadı${ref}. "Lisans bedelini öde" ile aynı iyzico sayfasına dönüp (gerekirse başka bir kartla) tamamlayabilirsiniz; ödeme iki kez alınmaz.`
      );
    } else {
      setError('');
      setFeedback(`Talep #${req.id} durumu: ${REQUEST_STATUS_META[req.status].label}.`);
    }
  }, [paymentReturn, loadingRequests, requests]);
  useEffect(() => {
    const target = searchParams.get('sozlesme');
    if (!target || loadingRequests) return;
    const req = requests.find((r) => String(r.id) === target);
    setActiveTab('requests');
    if (req?.status === 'approved') {
      setContractModalReq(req);
      setContractChecked(false);
    } else if (req) {
      setFeedback(`Talep #${req.id} artık sözleşme onayı beklemiyor.`);
    }
    setSearchParams({}, { replace: true });
  }, [searchParams, setSearchParams, requests, loadingRequests]);

  useEffect(() => {
    loadRequests();
  }, [loadRequests]);

  // iyzico sayfasından tarayıcının geri tuşuyla dönüş: sayfa önbellekten (bfcache) gelirse
  // "İşleniyor..." penceresi açık kalmasın, talepler yenilensin
  useEffect(() => {
    const onPageShow = (e: PageTransitionEvent) => {
      if (!e.persisted) return;
      setPaying(false);
      setPayModalReq(null);
      loadRequests();
    };
    window.addEventListener('pageshow', onPageShow);
    return () => window.removeEventListener('pageshow', onPageShow);
  }, [loadRequests]);

  const activeLicenseRequests = requests.filter(
    (r) => r.status === 'active' && r.license !== null
  );

  useEffect(() => {
    if (
      activeTab === 'usage' &&
      selectedLicenseId === null &&
      activeLicenseRequests.length > 0 &&
      activeLicenseRequests[0].license
    ) {
      setSelectedLicenseId(activeLicenseRequests[0].license.id);
    }
  }, [activeTab, selectedLicenseId, activeLicenseRequests]);

  const loadUsageReports = useCallback(async (licenseId: number) => {
    try {
      const data = await apiFetch<UsageReport[]>(
        `/api/licenses/${licenseId}/usage-reports`
      );
      setUsageList(data);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'Kullanım beyanları yüklenemedi.'
      );
    }
  }, []);

  useEffect(() => {
    if (activeTab === 'usage' && selectedLicenseId !== null) {
      loadUsageReports(selectedLicenseId);
    }
  }, [activeTab, selectedLicenseId, loadUsageReports]);

  const openRequestModal = (work: Work) => {
    setRequestModalWork(work);
    setIntendedUse('academic_noncommercial');
    setPurposeDesc('');
    setError('');
  };

  const handleCreateRequest = async (e: FormEvent) => {
    e.preventDefault();
    if (!requestModalWork) return;
    setSubmittingReq(true);
    setError('');
    setFeedback('');
    try {
      const created = await apiFetch<LicenseRequest>('/api/license-requests', {
        method: 'POST',
        body: JSON.stringify({
          work_id: requestModalWork.id,
          intended_use: intendedUse,
          purpose_description: purposeDesc.trim(),
        }),
      });
      setRequests((prev) => [created, ...prev]);
      setRequestModalWork(null);
      setActiveTab('requests');
      setFeedback(
        `#${created.id} numaralı lisans talebi oluşturuldu ve hak sahiplerinin onayına gönderildi.`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Talep oluşturulamadı.');
    } finally {
      setSubmittingReq(false);
    }
  };

  const handleAcceptContract = async (e: FormEvent) => {
    e.preventDefault();
    if (!contractModalReq) return;
    if (!contractChecked) {
      setError('Devam etmek için örnek sözleşmeyi onaylamanız gerekir.');
      return;
    }
    setError('');
    setFeedback('');
    try {
      const updated = await apiFetch<LicenseRequest>(
        `/api/license-requests/${contractModalReq.id}/accept-contract`,
        {
          method: 'POST',
          body: JSON.stringify({
            accepted: true,
            contract_template_version: 'v1.0',
          }),
        }
      );
      setRequests((prev) =>
        prev.map((r) => (r.id === updated.id ? updated : r))
      );
      setContractModalReq(null);
      setContractChecked(false);
      setFeedback(
        updated.status === 'active'
          ? `Ücretsiz lisansınız aktifleşti! Lisans No: ${updated.license?.license_number}`
          : 'Sözleşme kabul edildi. Artık ödeme adımına geçebilirsiniz.'
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Sözleşme kabul edilemedi.');
    }
  };

  const handlePay = async (e: FormEvent) => {
    e.preventDefault();
    if (!payModalReq) return;
    setPaying(true);
    setError('');
    setFeedback('');
    try {
      if (paymentProvider === 'iyzico') {
        const init = await apiFetch<IyzicoInitializeResponse>(
          `/api/license-requests/${payModalReq.id}/payments/iyzico/initialize`,
          {
            method: 'POST',
            body: JSON.stringify({
              idempotency_key: generateIdempotencyKey(payModalReq.id),
            }),
          }
        );
        if (init.payment.status === 'succeeded') {
          // Geri dönüşü kaybolmuş ödeme bu istekte sonuçlandı
          setFeedback(
            `Ödeme onaylandı! Lisansınız aktifleşti: ${init.license?.license_number ?? ''}`
          );
          setPayModalReq(null);
          await loadRequests();
          return;
        }
        if (init.payment_page_url && isIyzicoPaymentPage(init.payment_page_url)) {
          // Kart bilgisi iyzico'nun sayfasına girilir; bizim sunucumuza hiç gelmez (FR-4.7.5)
          window.location.assign(init.payment_page_url);
          return;
        }
        setError(init.error_message || 'Ödeme sayfası açılamadı. Lütfen tekrar deneyin.');
        await loadRequests();
        return;
      }

      const res = await apiFetch<PaymentAttemptResponse>(
        `/api/license-requests/${payModalReq.id}/pay`,
        {
          method: 'POST',
          body: JSON.stringify({
            idempotency_key: generateIdempotencyKey(payModalReq.id),
            simulation_scenario: payScenario,
          }),
        }
      );

      if (res.payment.status === 'succeeded') {
        setFeedback(
          `Ödeme onaylandı! Lisansınız aktifleşti: ${res.license?.license_number ?? ''}`
        );
        setPayModalReq(null);
      } else {
        setError(
          res.error_message ||
            'Ödeme başarısız oldu; lisans aktifleştirilmedi. Başka bir senaryo ile tekrar deneyebilirsiniz.'
        );
      }
      await loadRequests();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Ödeme işlemi başarısız.');
      await loadRequests();
    } finally {
      setPaying(false);
    }
  };

  const handleSubmitUsage = async (e: FormEvent) => {
    e.preventDefault();
    if (selectedLicenseId === null) return;
    if (!declarationAccepted) {
      setError('Kullanım beyanı onayı zorunludur.');
      return;
    }
    setSubmittingUsage(true);
    setError('');
    setFeedback('');
    try {
      await apiFetch<UsageReport>(
        `/api/licenses/${selectedLicenseId}/usage-reports`,
        {
          method: 'POST',
          body: JSON.stringify({
            usage_type: usageType,
            period_start: periodStart,
            period_end: periodEnd,
            model_name: modelName.trim() || null,
            description: usageDesc.trim(),
            declaration_accepted: true,
          }),
        }
      );
      setModelName('');
      setUsageDesc('');
      setDeclarationAccepted(false);
      setFeedback('Yapay zekâ kullanım beyanınız kaydedildi ve hak sahiplerine bildirildi.');
      await loadUsageReports(selectedLicenseId);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Beyan kaydedilemedi.');
    } finally {
      setSubmittingUsage(false);
    }
  };

  const actionNeededCount = requests.filter(
    (r) => r.status === 'approved' || r.status === 'awaiting_payment'
  ).length;

  return (
    <DashboardLayout
      title="Lisans Alıcısı Paneli"
      nav={[
        { key: 'catalog', label: <>Eser Kataloğu</> },
        { key: 'requests', label: <>Taleplerim & Ödeme ({requests.length})</> },
        { key: 'usage', label: <>Kullanım Beyanları</> },
        { key: 'audit', label: <>İşlem Geçmişi</> },
      ]}
      activeNav={activeTab}
      onNavigate={setActiveTab}
    >
      <div className="stats-grid">
        <div className="stat-card">
          <div className="stat-label">Lisanslanabilir Eserler</div>
          <div className="stat-value">{works.length}</div>
        </div>
        <div className="stat-card accent-amber">
          <div className="stat-label">Sözleşme / Ödeme Bekleyen</div>
          <div className="stat-value">{actionNeededCount}</div>
        </div>
        <div className="stat-card accent-sage">
          <div className="stat-label">Aktif Lisanslarım</div>
          <div className="stat-value">{activeLicenseRequests.length}</div>
        </div>
      </div>


      {error && (
        <div className="error-box" role="alert">
          {error}
        </div>
      )}
      {feedback && (
        <div className="success-box" role="status">
          {feedback}
        </div>
      )}

      {activeTab === 'catalog' && (
        <section className="card">
          <h2>Lisanslanabilir Eser Kataloğu</h2>
          <p className="muted-text" style={{ marginBottom: '1rem' }}>
            Yalnızca yazar ve yayınevi tarafından ortak onaylanan eserler listelenir. Türkçe karakter duyarlı arama yapabilirsiniz.
          </p>

          <div className="toolbar">
            <input
              type="search"
              aria-label="Başlık, yazar veya ISBN ara"
              placeholder="Başlık, yazar adı veya ISBN ile ara..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
            />
            <select
              aria-label="İzin seviyesi filtresi"
              value={permFilter}
              onChange={(e) =>
                setPermFilter(e.target.value as '' | PermissionLevel)
              }
            >
              <option value="">Tüm İzin Seviyeleri</option>
              <option value="academic_only">
                {PERMISSION_LABELS.academic_only}
              </option>
              <option value="commercial_included">
                {PERMISSION_LABELS.commercial_included}
              </option>
            </select>
          </div>

          {loadingCatalog ? (
            <p className="muted-text">Katalog yükleniyor...</p>
          ) : works.length === 0 ? (
            <div className="empty-state">
              Arama ölçütlerine uygun lisanslanabilir eser bulunamadı.
            </div>
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Eser / ISBN</th>
                    <th>Yazarlar & Yayınevi</th>
                    <th>İzin Seviyesi</th>
                    <th>Bedel & Süre</th>
                    <th>İşlem</th>
                  </tr>
                </thead>
                <tbody>
                  {works.map((w) => {
                    const t = w.current_terms;
                    return (
                      <tr key={w.id}>
                        <td>
                          <strong>{w.title}</strong>
                          <div className="muted-text">
                            ISBN: {w.isbn}
                            {w.publication_year ? ` · ${w.publication_year}` : ''}
                          </div>
                        </td>
                        <td>
                          <div>
                            {w.authors
                              .map((a) => `${a.first_name} ${a.last_name}`)
                              .join(', ')}
                          </div>
                          <div className="muted-text">
                            {w.publisher_name ?? 'Yayınevi'}
                          </div>
                        </td>
                        <td>
                          {t ? (
                            <span
                              className={`status-badge ${
                                t.permission_level === 'commercial_included'
                                  ? 'badge-sage'
                                  : 'badge-indigo'
                              }`}
                            >
                              {PERMISSION_LABELS[t.permission_level]}
                            </span>
                          ) : (
                            '—'
                          )}
                        </td>
                        <td>
                          {t ? (
                            <>
                              <strong>
                                {Number(t.fee_amount) === 0
                                  ? 'Ücretsiz'
                                  : formatMoney(t.fee_amount, t.currency)}
                              </strong>
                              <div className="muted-text">
                                {t.duration_months} ay
                              </div>
                            </>
                          ) : (
                            '—'
                          )}
                        </td>
                        <td>
                          <button
                            type="button"
                            className="btn-primary"
                            onClick={() => openRequestModal(w)}
                          >
                            Lisans Talep Et
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {activeTab === 'requests' && (
        <section className="card">
          <h2>Lisans Taleplerim</h2>
          {loadingRequests ? (
            <p className="muted-text">Talepler yükleniyor...</p>
          ) : requests.length === 0 ? (
            <div className="empty-state">
              Henüz lisans talebiniz bulunmuyor. Katalogdan eser seçip talep oluşturabilirsiniz.
            </div>
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Eser / Talep</th>
                    <th>Kullanım Amacı</th>
                    <th>Bedel</th>
                    <th>Durum</th>
                    <th>Lisans / İşlem</th>
                  </tr>
                </thead>
                <tbody>
                  {requests.map((req) => {
                    const meta = REQUEST_STATUS_META[req.status];
                    return (
                      <tr key={req.id}>
                        <td>
                          <strong>{req.work_title}</strong>
                          <div className="muted-text">
                            #{req.id} · ISBN: {req.work_isbn}
                          </div>
                          {req.rejection_reason && (
                            <div
                              style={{
                                fontSize: '0.8rem',
                                color: 'var(--rose-text)',
                                marginTop: 4,
                              }}
                            >
                              Ret Gerekçesi: {req.rejection_reason}
                            </div>
                          )}
                        </td>
                        <td>
                          <div>
                            <strong>
                              {INTENDED_USE_LABELS[req.intended_use]}
                            </strong>
                          </div>
                          <div className="muted-text">
                            {req.purpose_description}
                          </div>
                        </td>
                        <td>
                          {Number(req.fee_amount ?? 0) === 0
                            ? 'Ücretsiz'
                            : formatMoney(req.fee_amount, req.currency)}
                        </td>
                        <td>
                          <span className={`status-badge ${meta.badge}`}>
                            {meta.label}
                          </span>
                        </td>
                        <td>
                          {req.status === 'approved' && (
                            <button
                              type="button"
                              className="btn-primary"
                              onClick={() => {
                                setContractModalReq(req);
                                setContractChecked(false);
                                setError('');
                              }}
                            >
                              Sözleşmeyi Onayla
                            </button>
                          )}
                          {pendingIyzicoPayment(req) && (
                            <div className="muted-text" style={{ marginBottom: 6 }}>
                              {pendingPaymentNote(req)}
                            </div>
                          )}
                          {req.status === 'awaiting_payment' &&
                            !pendingIyzicoPayment(req)?.review_flagged_at && (
                            <button
                              type="button"
                              className="btn-success"
                              onClick={() => {
                                setPayModalReq(req);
                                setPayScenario('success');
                                setError('');
                              }}
                            >
                              {paymentProvider === 'iyzico'
                                ? 'Lisans bedelini öde'
                                : 'Ödeme Yap'}
                            </button>
                          )}
                          {req.license && (
                            <div>
                              <code className="code-pill">
                                {req.license.license_number}
                              </code>
                              <div className="muted-text" style={{ marginTop: 4 }}>
                                {formatDate(req.license.starts_on)} –{' '}
                                {formatDate(req.license.ends_on)}
                              </div>
                              <div className="muted-text">
                                {req.usage_report_count} kullanım raporu bildirildi
                              </div>
                            </div>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {activeTab === 'usage' && (
        <section className="card">
          <h2>Aktif Lisans Kullanım Beyanları</h2>
          {activeLicenseRequests.length === 0 ? (
            <div className="empty-state">
              Kullanım beyanı girebilmek için en az bir aktif lisansınız olmalıdır.
            </div>
          ) : (
            <>
              <div className="form-group">
                <label htmlFor="usage-lic-select">Aktif Lisans Seçin</label>
                <select
                  id="usage-lic-select"
                  value={selectedLicenseId ?? ''}
                  onChange={(e) => setSelectedLicenseId(Number(e.target.value))}
                >
                  {activeLicenseRequests.map(
                    (r) =>
                      r.license && (
                        <option key={r.license.id} value={r.license.id}>
                          {r.license.license_number} — {r.work_title} (Bitiş:{' '}
                          {formatDate(r.license.ends_on)})
                        </option>
                      )
                  )}
                </select>
              </div>

              <form onSubmit={handleSubmitUsage} className="sub-panel">
                <h3 style={{ marginBottom: '0.75rem' }}>
                  Yeni Kullanım Beyanı Bildir
                </h3>
                <div className="form-grid">
                  <div className="form-group">
                    <label htmlFor="u-type">Kullanım Türü</label>
                    <select
                      id="u-type"
                      value={usageType}
                      onChange={(e) =>
                        setUsageType(e.target.value as AiUsageType)
                      }
                    >
                      <option value="pretraining">
                        {AI_USAGE_LABELS.pretraining}
                      </option>
                      <option value="fine_tuning">
                        {AI_USAGE_LABELS.fine_tuning}
                      </option>
                      <option value="evaluation">
                        {AI_USAGE_LABELS.evaluation}
                      </option>
                      <option value="other">{AI_USAGE_LABELS.other}</option>
                    </select>
                  </div>
                  <div className="form-group">
                    <label htmlFor="u-model">YZ Model Adı (İsteğe bağlı)</label>
                    <input
                      id="u-model"
                      type="text"
                      value={modelName}
                      onChange={(e) => setModelName(e.target.value)}
                      placeholder="Örn: Gazi-LLM-7B-v1"
                    />
                  </div>
                  <div className="form-group">
                    <label htmlFor="u-start">Dönem Başlangıcı</label>
                    <input
                      id="u-start"
                      type="date"
                      required
                      value={periodStart}
                      onChange={(e) => setPeriodStart(e.target.value)}
                    />
                  </div>
                  <div className="form-group">
                    <label htmlFor="u-end">Dönem Bitişi</label>
                    <input
                      id="u-end"
                      type="date"
                      required
                      value={periodEnd}
                      onChange={(e) => setPeriodEnd(e.target.value)}
                    />
                  </div>
                </div>
                <div className="form-group">
                  <label htmlFor="u-desc">
                    Kullanım Kapsamı Açıklaması (En az 10 karakter)
                  </label>
                  <textarea
                    id="u-desc"
                    rows={3}
                    required
                    minLength={10}
                    value={usageDesc}
                    onChange={(e) => setUsageDesc(e.target.value)}
                    placeholder="Eserin eğitim derleminde hangi kapsamda kullanıldığını açıklayın..."
                  />
                </div>
                <label className="checkbox-row" htmlFor="u-decl">
                  <input
                    id="u-decl"
                    type="checkbox"
                    checked={declarationAccepted}
                    onChange={(e) => setDeclarationAccepted(e.target.checked)}
                  />
                  <span>
                    Eseri yalnızca lisans sözleşmesi kapsamı içinde kullandığımı beyan ederim.
                  </span>
                </label>
                <button
                  type="submit"
                  className="btn-primary"
                  disabled={submittingUsage}
                >
                  {submittingUsage ? 'Gönderiliyor...' : 'Beyanı Kaydet'}
                </button>
              </form>

              <h3 style={{ marginTop: '1.25rem', marginBottom: '0.6rem' }}>
                Önceki Beyanlar
              </h3>
              {usageList.length === 0 ? (
                <div className="empty-state">
                  Bu lisans için henüz beyan girilmemiş.
                </div>
              ) : (
                <div className="table-wrap">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Tür</th>
                        <th>Model</th>
                        <th>Dönem</th>
                        <th>Açıklama</th>
                        <th>Bildirim Tarihi</th>
                      </tr>
                    </thead>
                    <tbody>
                      {usageList.map((u) => (
                        <tr key={u.id}>
                          <td>{AI_USAGE_LABELS[u.usage_type]}</td>
                          <td>{u.model_name ?? '—'}</td>
                          <td style={{ whiteSpace: 'nowrap' }}>
                            {formatDate(u.period_start)} –{' '}
                            {formatDate(u.period_end)}
                          </td>
                          <td>{u.description}</td>
                          <td style={{ whiteSpace: 'nowrap' }}>
                            {formatDateTime(u.reported_at)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          )}
        </section>
      )}

      {activeTab === 'audit' && <AuditLogSection />}

      {requestModalWork && (
        <div className="modal-backdrop" role="dialog" aria-modal="true">
          <div className="modal-card">
            <h2>Lisans Talebi Oluştur</h2>
            <p className="muted-text" style={{ marginBottom: '1rem' }}>
              <strong>{requestModalWork.title}</strong> (ISBN:{' '}
              {requestModalWork.isbn})
            </p>
            <form onSubmit={handleCreateRequest}>
              <div className="form-group">
                <label htmlFor="req-use">Kullanım Amacı Türü</label>
                <select
                  id="req-use"
                  value={intendedUse}
                  onChange={(e) =>
                    setIntendedUse(e.target.value as IntendedUse)
                  }
                >
                  <option value="academic_noncommercial">
                    {INTENDED_USE_LABELS.academic_noncommercial}
                  </option>
                  {requestModalWork.current_terms?.permission_level ===
                    'commercial_included' && (
                    <option value="commercial">
                      {INTENDED_USE_LABELS.commercial}
                    </option>
                  )}
                </select>
                {requestModalWork.current_terms?.permission_level ===
                  'academic_only' && (
                  <div className="muted-text" style={{ marginTop: 4 }}>
                    Bu eser yalnızca akademik / ticari olmayan kullanıma açıktır.
                  </div>
                )}
              </div>
              <div className="form-group">
                <label htmlFor="req-purpose">
                  Kullanım Amacı Açıklaması (En az 10 karakter)
                </label>
                <textarea
                  id="req-purpose"
                  rows={3}
                  required
                  minLength={10}
                  value={purposeDesc}
                  onChange={(e) => setPurposeDesc(e.target.value)}
                  placeholder="Eseri hangi model eğitimi veya araştırma kapsamında kullanacağınızı yazın..."
                />
              </div>
              <div className="action-group">
                <button
                  type="submit"
                  className="btn-primary"
                  disabled={submittingReq}
                >
                  {submittingReq ? 'Gönderiliyor...' : 'Talebi Gönder'}
                </button>
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => setRequestModalWork(null)}
                >
                  İptal
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {contractModalReq && (
        <div className="modal-backdrop" role="dialog" aria-modal="true">
          <div className="modal-card">
            <h2>Örnek Lisans Sözleşmesi (v1.0)</h2>
            <p className="muted-text">
              {contractModalReq.work_title} — Talep #{contractModalReq.id}
            </p>
            <div className="contract-box">
              <strong>ÖRNEK SÖZLEŞME UYARISI (FSEK md. 52 — Pilot Sürüm):</strong>{' '}
              Bu metin akademik pilot uygulama kapsamında hazırlanmış örnek
              sözleşmedir ve gerçek hukuki hak devri niteliği taşımaz. Lisans
              Alıcısı, eseri yalnızca aşağıdaki koşullarla yapay zekâ eğitiminde
              kullanmayı ve dönemlik kullanım beyanlarını eksiksiz bildirmeyi taahhüt
              eder. Eserin tam metninin üçüncü taraflarla paylaşılması yasaktır.
            </div>
            {/* FR-4.7.1: eser, lisanslanan hak, izin seviyesi, süre, bedel, kullanım amacı */}
            <dl className="contract-terms">
              <dt>Eser</dt>
              <dd>
                {contractModalReq.work_title} (ISBN: {contractModalReq.work_isbn})
              </dd>
              <dt>Lisanslanan hak</dt>
              <dd>Eserin yapay zekâ modeli eğitiminde kullanılması (münhasır olmayan)</dd>
              <dt>İzin seviyesi</dt>
              <dd>
                {contractModalReq.permission_level
                  ? PERMISSION_LABELS[contractModalReq.permission_level]
                  : '—'}
              </dd>
              <dt>Süre</dt>
              <dd>{contractModalReq.duration_months ?? 36} ay</dd>
              <dt>Lisans bedeli</dt>
              <dd>
                {contractModalReq.fee_amount !== null
                  ? formatMoney(contractModalReq.fee_amount, contractModalReq.currency)
                  : '—'}
              </dd>
              <dt>Kullanım amacı</dt>
              <dd>
                {INTENDED_USE_LABELS[contractModalReq.intended_use]} —{' '}
                {contractModalReq.purpose_description}
              </dd>
            </dl>
            <form onSubmit={handleAcceptContract}>
              <label className="checkbox-row" htmlFor="contract-accept">
                <input
                  id="contract-accept"
                  type="checkbox"
                  checked={contractChecked}
                  onChange={(e) => setContractChecked(e.target.checked)}
                />
                <span>
                  Örnek lisans sözleşmesini okudum ve kabul ediyorum.
                </span>
              </label>
              <div className="action-group">
                <button type="submit" className="btn-primary">
                  Kabul Et ve Devam Et
                </button>
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => setContractModalReq(null)}
                >
                  Vazgeç
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {payModalReq && (
        <div className="modal-backdrop" role="dialog" aria-modal="true">
          <div className="modal-card">
            <h2>
              {paymentProvider === 'iyzico'
                ? 'Lisans Bedelini Öde (iyzico test sayfası)'
                : 'Ödeme Simülasyonu'}
            </h2>
            <p className="muted-text" style={{ marginBottom: '0.75rem' }}>
              {payModalReq.work_title} — Ödenecek Tutar:{' '}
              <strong>
                {formatMoney(payModalReq.fee_amount, payModalReq.currency)}
              </strong>
            </p>
            {paymentProvider === 'iyzico' ? (
              // NFR-EMN-5: test ortamı açıkça belirtilir; kart bilgisi yalnızca iyzico'ya girilir
              <div className="info-box">
                <strong>Test ortamı: gerçek para çekilmez.</strong> Kart
                bilgisi yalnızca iyzico'nun sayfasına girilir, bizde
                saklanmaz. Test kartı: 5528 7900 0000 0008, son kullanma
                ileri bir tarih, CVC 123, 3D Secure şifresi 283126.
              </div>
            ) : (
              <div className="info-box">
                <strong>Güvenlik Notu:</strong> Pilot ortamında kart bilgisi
                alınmaz ve saklanmaz. Ödeme başarılı olduğunda %15 platform
                komisyonu ve %85 hak sahibi payları tek ACID işlemde kaydedilir.
              </div>
            )}
            <form onSubmit={handlePay}>
              {paymentProvider === 'simulasyon' && (
              <div className="form-group">
                <label htmlFor="pay-scenario">Simülasyon Senaryosu</label>
                <select
                  id="pay-scenario"
                  value={payScenario}
                  onChange={(e) =>
                    setPayScenario(e.target.value as SimulationScenario)
                  }
                >
                  <option value="success">Başarılı Ödeme</option>
                  <option value="insufficient_funds">Yetersiz Bakiye</option>
                  <option value="invalid_card">Geçersiz Kart</option>
                  <option value="suspected_fraud">Şüpheli İşlem</option>
                  <option value="provider_error">Ödeme Sağlayıcı Hatası</option>
                </select>
              </div>
              )}
              <div className="action-group">
                <button
                  type="submit"
                  className="btn-success"
                  disabled={paying}
                >
                  {paying
                    ? 'İşleniyor...'
                    : paymentProvider === 'iyzico'
                      ? "iyzico'da Öde"
                      : 'Ödemeyi Tamamla'}
                </button>
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => setPayModalReq(null)}
                >
                  Vazgeç
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </DashboardLayout>
  );
}