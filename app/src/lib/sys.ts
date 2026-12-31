import { useSyncExternalStore } from "react";
import type { SystemInfo } from "./api";

/** The hardware readings come every two seconds; kept outside React's tree, so only what shows them is drawn again. */
let now: SystemInfo | null = null;
const watching = new Set<() => void>();
export const setSys = (s: SystemInfo | null) => { now = s; watching.forEach((f) => f()); };
export const useSys = () => useSyncExternalStore((f) => { watching.add(f); return () => { watching.delete(f); }; }, () => now);
