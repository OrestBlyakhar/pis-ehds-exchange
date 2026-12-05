export function screensFor(role) {
  if (role === "PAT") return ["consent", "audit"];
  if (role === "DOC") return ["doctor"];
  if (role === "RES") return ["research"];
  if (role === "DG") return ["audit"];
  return [];
}
