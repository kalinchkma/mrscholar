export type Platform = "mac" | "windows" | "linux";

/** Desktop platform from the user agent (no plugin dependency); unknown agents count as Linux. */
export function detectPlatform(ua: string = typeof navigator === "undefined" ? "" : navigator.userAgent): Platform {
  if (/Macintosh|Mac OS X|Mac_PowerPC/i.test(ua)) return "mac";
  if (/Windows|Win64|Win32/i.test(ua)) return "windows";
  return "linux";
}
