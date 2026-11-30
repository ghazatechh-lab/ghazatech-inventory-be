export const BRANCH_DATABASE_MODES = {
  MASTER: "MASTER",
  VAT: "VAT",
  NON_VAT: "NON_VAT",
};

export function getStoredBranchId() {
  // AuthProvider stores the currently selected branch in branch_override.
  // Prefer it over legacy keys so API headers always match the branch shown in
  // the global selector.
  const override = window.localStorage.getItem("branch_override");
  if (override) {
    try {
      const parsed = JSON.parse(override);
      const value =
        parsed && typeof parsed === "object"
          ? parsed.id ?? parsed.branch_id ?? parsed.value ?? null
          : parsed;

      if (
        value !== null &&
        value !== undefined &&
        value !== "" &&
        value !== "all"
      ) {
        return String(value);
      }
    } catch (_) {
      // Fall through to legacy keys for older stored sessions.
    }
  }

  const keys = ["activeBranchId", "selectedBranchId", "branchId", "branch_id"];
  for (const key of keys) {
    const value = window.localStorage.getItem(key);
    if (value && value !== "all") return value;
  }
  return "";
}

function getAssignedBranchFromSession() {
  try {
    const user = JSON.parse(window.localStorage.getItem("user") || "null");
    if (!user) return null;
    const permissions = [user.permissions, user.effective_permissions].flatMap((x) => Array.isArray(x) ? x : []);
    const role = String(user.role_code || user.role_detail?.code || user.role?.code || "").toUpperCase();
    const unrestricted = user.is_superuser === true || ["ADMIN", "SUPER_ADMIN"].includes(role)
      || permissions.some((p) => ["*", "branches.view_all", "branches.switch"].includes(String(p)));
    if (unrestricted) return null;
    return user.branch?.id ?? user.branch_id ?? user.branch_detail?.id
      ?? user.employee?.branch_id ?? user.employee_detail?.branch ?? null;
  } catch (_error) {
    return null;
  }
}

export function attachBranchHeader(config = {}) {
  // An explicit request-scoped branch must take precedence over localStorage.
  // This is especially important for tenant CRUD and consolidated catalog reads.
  const explicit = config.headers?.get?.("X-Branch-ID") ?? config.headers?.["X-Branch-ID"] ?? config.headers?.["x-branch-id"];
  if (explicit !== undefined && explicit !== null && String(explicit).trim() !== "") return config;
  const branchId = getAssignedBranchFromSession() || getStoredBranchId();
  if (!branchId) return config;
  return {
    ...config,
    headers: {
      ...(config.headers || {}),
      "X-Branch-ID": String(branchId),
    },
  };
}
