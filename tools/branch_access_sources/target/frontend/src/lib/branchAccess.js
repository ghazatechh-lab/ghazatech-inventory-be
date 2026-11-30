import { canViewAllBranches, isAdmin } from "@/lib/permissions";

export const getUserBranchId = (user) =>
  user?.branch?.id ??
  (typeof user?.branch === "number" || typeof user?.branch === "string" ? user.branch : null) ??
  user?.branch_id ??
  user?.branch_detail?.id ??
  user?.employee?.branch?.id ??
  user?.employee?.branch_id ??
  user?.employee_detail?.branch?.id ??
  user?.employee_detail?.branch ??
  null;

export const getAccessibleBranches = (branches, user) => {
  const values = Array.isArray(branches) ? branches : [];

  if (isAdmin(user) || canViewAllBranches(user)) {
    return values;
  }

  const userBranchId = getUserBranchId(user);

  if (!userBranchId) {
    return [];
  }

  return values.filter((branch) => String(branch.id) === String(userBranchId));
};

export const canSelectAnyBranch = (user) =>
  isAdmin(user) || canViewAllBranches(user);

