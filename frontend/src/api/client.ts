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

interface FastApiValidationItem {
  loc?: (string | number)[];
  msg?: string;
}

function extractErrorMessage(data: unknown, fallback: string): string {
  if (typeof data === 'object' && data !== null && 'detail' in data) {
    const detail = (data as { detail: unknown }).detail;
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail) && detail.length > 0) {
      const first = detail[0] as FastApiValidationItem;
      if (first?.msg) {
        const field = first.loc ? first.loc[first.loc.length - 1] : '';
        return field ? `${field}: ${first.msg}` : first.msg;
      }
    }
  }
  return fallback;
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
    throw new Error(
      extractErrorMessage(data, `Sunucu hatası (${response.status})`)
    );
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
    throw new Error(`Dosya indirilemedi (${response.status})`);
  }

  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}