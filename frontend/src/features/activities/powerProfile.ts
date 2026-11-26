import type { FtpSuggestion, PowerProfile } from "./types";

/** Days of power the profile looks at. */
export const PROFILE_DAYS = 150;

/** Which FTP a suggestion is for: the regular one or the one on a trainer. */
export type FtpKind = "ftp" | "indoor";

const dismissedKey = (athleteId: string, kind: FtpKind) =>
  `${kind === "indoor" ? "indoor-" : ""}ftp-suggestion-dismissed:${athleteId}`;

export function ftpSuggestion(profile: PowerProfile | undefined, kind: FtpKind = "ftp"): FtpSuggestion | null {
  return (kind === "indoor" ? profile?.indoor_ftp_suggestion : profile?.ftp_suggestion) ?? null;
}

/** The FTP a suggestion would replace: the indoor one falls back on the regular FTP. */
export function currentFtp(profile: PowerProfile | undefined, kind: FtpKind = "ftp"): number | null {
  if (kind === "indoor" && profile?.indoor_ftp_current_w != null) return profile.indoor_ftp_current_w;
  return profile?.ftp_current_w ?? null;
}

/** The suggestion as a whole number of watts, which is what gets saved. */
export function suggestedFtp(profile: PowerProfile | undefined, kind: FtpKind = "ftp"): number | null {
  const suggestion = ftpSuggestion(profile, kind);
  return suggestion ? Math.round(suggestion.ftp_w) : null;
}

/** "Not now" is remembered per rider, per kind and per value, so a changed suggestion asks again. */
export function isDismissed(athleteId: string, watts: number, kind: FtpKind = "ftp"): boolean {
  try {
    return localStorage.getItem(dismissedKey(athleteId, kind)) === String(watts);
  } catch {
    return false;
  }
}

export function dismiss(athleteId: string, watts: number, kind: FtpKind = "ftp"): void {
  try {
    localStorage.setItem(dismissedKey(athleteId, kind), String(watts));
  } catch {
    // Storage can be blocked; the prompt then simply comes back next time.
  }
}

/** Joules of anaerobic work capacity (W′) as kilojoules. */
export function wPrimeKj(joules: number): number {
  return joules / 1000;
}

/** Whether the fit is a line worth showing: it needs a decent R² over enough efforts. */
export function fitIsTrustworthy(profile: PowerProfile | undefined): boolean {
  const fit = profile?.critical_power;
  return !!fit && fit.r_squared >= 0.98 && fit.points >= 3;
}
