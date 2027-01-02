import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { TOKEN_STORAGE_KEY } from "../api/client";
import { useAuditLogStore } from "../features/auditLogs/auditLogStore";
import { useCriminalCasesStore } from "../features/criminalCases/criminalCasesStore";
import * as authService from "../services/authService";
import { sendPresenceHeartbeat } from "../services/presenceService";
import type { AuthUser, LoginPayload, RegisterPayload, RegisterResponse } from "../types/auth";
import { forgetRememberedState } from "../utils/rememberedState";

interface AuthContextValue {
  token: string | null;
  user: AuthUser | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  login: (payload: LoginPayload) => Promise<AuthUser>;
  register: (payload: RegisterPayload) => Promise<RegisterResponse>;
  changePassword: (currentPassword: string, newPassword: string) => Promise<void>;
  logout: () => void;
  signOut: () => Promise<void>;
  getCurrentUser: () => Promise<AuthUser | null>;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

interface AuthProviderProps {
  children: ReactNode;
}

export function AuthProvider({ children }: AuthProviderProps) {
  const [token, setToken] = useState<string | null>(() =>
    sessionStorage.getItem(TOKEN_STORAGE_KEY)
  );
  const [user, setUser] = useState<AuthUser | null>(null);
  const [isLoading, setIsLoading] = useState(Boolean(token));

  const logout = useCallback(() => {
    authService.logout();
    useAuditLogStore.getState().clearLogs();
    useCriminalCasesStore.getState().clearRecords();
    forgetRememberedState();
    setToken(null);
    setUser(null);
  }, []);

  const getCurrentUser = useCallback(async () => {
    if (!sessionStorage.getItem(TOKEN_STORAGE_KEY)) {
      setUser(null);
      return null;
    }

    try {
      const currentUser = await authService.getMe();
      useAuditLogStore.getState().scopeToViewer(currentUser);
      setUser(currentUser);
      return currentUser;
    } catch (error) {
      const status = (error as { response?: { status?: number } })?.response?.status;
      if (status === 401 || status === 403) {
        logout();
      }
      return null;
    }
  }, [logout]);

  useEffect(() => {
    let cancelled = false;

    async function hydrateUser() {
      if (!token) {
        setIsLoading(false);
        return;
      }

      const currentUser = await getCurrentUser();

      if (!cancelled) {
        setUser(currentUser);
        setIsLoading(false);
      }
    }

    void hydrateUser();

    return () => {
      cancelled = true;
    };
  }, [getCurrentUser, token]);

  useEffect(() => {
    function handleUnauthorized() {
      logout();
      window.location.assign("/login");
    }

    window.addEventListener("jurisguard:unauthorized", handleUnauthorized);
    return () => window.removeEventListener("jurisguard:unauthorized", handleUnauthorized);
  }, [logout]);

  useEffect(() => {
    if (!token) return;

    let interactionPending = true;
    const markInteraction = () => { interactionPending = true; };
    const sendHeartbeat = () => {
      const interacting = interactionPending && document.visibilityState === "visible";
      interactionPending = false;
      void sendPresenceHeartbeat(interacting).catch(() => undefined);
    };
    const handleVisibilityChange = () => {
      if (document.visibilityState === "visible") interactionPending = true;
      sendHeartbeat();
    };

    window.addEventListener("pointerdown", markInteraction, { passive: true });
    window.addEventListener("keydown", markInteraction);
    window.addEventListener("touchstart", markInteraction, { passive: true });
    window.addEventListener("scroll", markInteraction, { passive: true });
    document.addEventListener("visibilitychange", handleVisibilityChange);
    sendHeartbeat();
    const timer = window.setInterval(sendHeartbeat, 30_000);

    return () => {
      window.clearInterval(timer);
      window.removeEventListener("pointerdown", markInteraction);
      window.removeEventListener("keydown", markInteraction);
      window.removeEventListener("touchstart", markInteraction);
      window.removeEventListener("scroll", markInteraction);
      document.removeEventListener("visibilitychange", handleVisibilityChange);
    };
  }, [token]);

  const value = useMemo<AuthContextValue>(
    () => ({
      token,
      user,
      isAuthenticated: Boolean(token && user),
      isLoading,
      login: async (payload) => {
        const response = await authService.login(payload);
        sessionStorage.setItem(TOKEN_STORAGE_KEY, response.access_token);
        try {
          const currentUser = await authService.getMe();
          authService.saveTrustedDeviceToken(
            payload.email,
            response.mfa_trusted_device_token,
          );
          useAuditLogStore.getState().scopeToViewer(currentUser);
          setUser(currentUser);
          setToken(response.access_token);
          return currentUser;
        } catch (error) {
          sessionStorage.removeItem(TOKEN_STORAGE_KEY);
          throw error;
        }
      },
      register: authService.register,
      changePassword: async (currentPassword, newPassword) => {
        // The server ends the old session and returns a new one.
        const response = await authService.changePassword(currentPassword, newPassword);
        sessionStorage.setItem(TOKEN_STORAGE_KEY, response.access_token);
        setUser((current) => current && { ...current, must_change_password: false });
        setToken(response.access_token);
      },
      logout,
      signOut: async () => {
        if (sessionStorage.getItem(TOKEN_STORAGE_KEY)) {
          await authService.revokeSession();
        }
        logout();
      },
      getCurrentUser,
    }),
    [getCurrentUser, isLoading, logout, token, user]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const context = useContext(AuthContext);

  if (!context) {
    throw new Error("useAuth must be used inside AuthProvider.");
  }

  return context;
}

