import {
  createContext,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from 'react';
import {
  NETWORK_ERROR_MESSAGE,
  UNAUTHORIZED_EVENT,
  apiFetch, clearToken, getToken, setToken } from '../api/client';
import type { RegisterPayload, TokenResponse, User } from '../types';

interface AuthContextType {
  user: User | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<User>;
  register: (payload: RegisterPayload) => Promise<User>;
  logout: () => void;
  // FR-4.1.16: oturum süresi dolduğu için girişe dönüldüyse giriş sayfası bilgi gösterir
  sessionExpired: boolean;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState<boolean>(() => Boolean(getToken()));
  const [sessionExpired, setSessionExpired] = useState(false);

  // Herhangi bir istekte 401 gelirse kullanıcı düşürülür; ProtectedRoute girişe yönlendirir
  useEffect(() => {
    // Olay yalnızca belirteçli bir istek 401 aldığında yayınlanır
    const onUnauthorized = () => {
      setSessionExpired(true);
      setUser(null);
    };
    window.addEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
  }, []);

  // Sayfa yenilendiğinde mevcut JWT geçerliyse kullanıcıyı sunucudan çek
  useEffect(() => {
    const token = getToken();
    if (!token) {
      setLoading(false);
      return;
    }

    apiFetch<User>('/api/auth/me')
      .then((me) => setUser(me))
      .catch((err) => {
        // Ağ hatasında belirteç korunur (FR-4.13.2); 401 zaten apiFetch içinde temizlenir
        if (!(err instanceof Error && err.message === NETWORK_ERROR_MESSAGE)) clearToken();
        setUser(null);
      })
      .finally(() => setLoading(false));
  }, []);

  const login = async (email: string, password: string): Promise<User> => {
    const res = await apiFetch<TokenResponse>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    });
    setToken(res.access_token);
    setSessionExpired(false);
    setUser(res.user);
    return res.user;
  };

  const register = async (payload: RegisterPayload): Promise<User> => {
    await apiFetch<User>('/api/auth/register', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
    // Kayıt başarılı olunca doğrudan oturum aç
    return login(payload.email, payload.password);
  };

  const logout = () => {
    clearToken();
    setSessionExpired(false);
    setUser(null);
  };

  return (
    <AuthContext.Provider value={{ user, loading, login, register, logout, sessionExpired }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth, AuthProvider içinde kullanılmalıdır.');
  }
  return ctx;
}