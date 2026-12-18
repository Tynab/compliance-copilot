export type User = {
  id: string;
  name: string;
  email: string;
  organization_id: string;
  department: string;
  roles: string[];
};

const TOKEN_KEY = "procurement_token";
const USER_KEY = "procurement_user";

function storage(): Storage | null {
  return typeof window === "undefined" ? null : window.localStorage;
}

export function parseUser(raw: string | null): User | null {
  if (!raw) return null;
  try {
    const value = JSON.parse(raw) as Partial<User>;
    if (!value || typeof value.name !== "string" || typeof value.organization_id !== "string" || !Array.isArray(value.roles)) return null;
    return {
      id: String(value.id ?? ""),
      name: value.name,
      email: String(value.email ?? ""),
      organization_id: value.organization_id,
      department: String(value.department ?? ""),
      roles: value.roles.filter((role): role is string => typeof role === "string"),
    };
  } catch {
    return null;
  }
}

export function getToken(): string {
  return storage()?.getItem(TOKEN_KEY) ?? "";
}

export function getUser(): User | null {
  return parseUser(storage()?.getItem(USER_KEY) ?? null);
}

export function isAdmin(user: User | null | undefined): boolean {
  return Boolean(user?.roles.includes("workspace_admin"));
}

export function saveSession(token: string, user: User): void {
  storage()?.setItem(TOKEN_KEY, token);
  storage()?.setItem(USER_KEY, JSON.stringify(user));
}

export function clearSession(): void {
  storage()?.removeItem(TOKEN_KEY);
  storage()?.removeItem(USER_KEY);
}
