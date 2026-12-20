const TOKEN_KEY = 'eserlisans_token';

// FR-4.1.17: belirteç tarayıcının oturum deposunda (sessionStorage) tutulur; sekme kapanınca silinir.
export function getToken(): string | null {
  return sessionStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string): void {
  sessionStorage.setItem(TOKEN_KEY, token);
}

export function clearToken(): void {
  sessionStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(TOKEN_KEY); // önceki sürümden kalmış belirteç varsa temizlenir
}

// FR-4.1.16: oturum belirteci süresi dolmuş/geçersizse AuthContext bu olayı dinleyip girişe yönlendirir.
export const UNAUTHORIZED_EVENT = 'eserlisans:unauthorized';

function handleUnauthorized(hadToken: boolean): void {
  if (!hadToken) return; // giriş formundaki hatalı şifre (401) yönlendirme gerektirmez
  clearToken();
  window.dispatchEvent(new Event(UNAUTHORIZED_EVENT));
}

// FR-4.13.2: sunucuya ulaşılamadığında gösterilen mesaj (form verileri silinmez; çağıran yalnızca hatayı gösterir)
export const NETWORK_ERROR_MESSAGE =
  'Sunucuya ulaşılamadı. Bağlantınızı kontrol edip yeniden deneyin.';

// Ağ hatası (fetch TypeError) ya da ters vekilin arka uca ulaşamadığı durumlar (502/503/504)
async function fetchOrNetworkError(path: string, init: RequestInit): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(path, init);
  } catch {
    throw new Error(NETWORK_ERROR_MESSAGE);
  }
  if (response.status === 502 || response.status === 503 || response.status === 504) {
    throw new Error(NETWORK_ERROR_MESSAGE);
  }
  return response;
}

// FR-4.13.1: arka uç doğrulama hatalarını Türkçe ve alan bazlı döndürür
export interface FieldError {
  field: string | null;
  label: string | null;
  message: string;
}

export class ApiError extends Error {
  status: number;
  fieldErrors: FieldError[];

  constructor(message: string, status: number, fieldErrors: FieldError[] = []) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.fieldErrors = fieldErrors;
  }
}

function toApiError(data: unknown, status: number): ApiError {
  // UI-3: kullanıcıya teknik hata kodu gösterilmez
  const fallback = 'Beklenmeyen bir hata oluştu. Lütfen yeniden deneyin.';
  if (typeof data !== 'object' || data === null) return new ApiError(fallback, status);
  const body = data as { detail?: unknown; errors?: unknown };
  const fieldErrors = Array.isArray(body.errors) ? (body.errors as FieldError[]) : [];
  if (fieldErrors.length > 0) {
    // Her alanın mesajı ayrı satırda gösterilir (.error-box white-space: pre-line)
    const unique = Array.from(new Set(fieldErrors.map((e) => e.message)));
    return new ApiError(unique.join('\n'), status, fieldErrors);
  }
  if (typeof body.detail === 'string') return new ApiError(body.detail, status);
  return new ApiError(fallback, status);
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const token = getToken();
  const headers = new Headers(options.headers);

  if (
    !headers.has('Content-Type') &&
    options.body &&
    !(options.body instanceof FormData)
  ) {
    headers.set('Content-Type', 'application/json');
  }
  if (token) {
    headers.set('Authorization', `Bearer ${token}`);
  }

  const response = await fetchOrNetworkError(path, {
    ...options,
    headers,
  });

  if (response.status === 204) {
    return undefined as T;
  }

  const text = await response.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }
  }

  if (response.status === 401) {
    handleUnauthorized(Boolean(token));
  }

  if (!response.ok) {
    throw toApiError(data, response.status);
  }

  return data as T;
}

export async function downloadAuthenticatedFile(
  path: string,
  filename: string
): Promise<void> {
  const token = getToken();
  const headers = new Headers();
  if (token) {
    headers.set('Authorization', `Bearer ${token}`);
  }

  const response = await fetchOrNetworkError(path, { headers });
  if (response.status === 401) {
    handleUnauthorized(Boolean(token));
  }
  if (!response.ok) {
    throw new Error('Dosya indirilemedi. Lütfen yeniden deneyin.');
  }

  // Sunucunun verdiği ad kullanılır (UC-17: eserlisans-lisans-raporu-YYYY-AA-GG.csv)
  const disposition = response.headers.get('Content-Disposition') ?? '';
  const serverName = /filename="([^"]+)"/.exec(disposition)?.[1];
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = serverName ?? filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}