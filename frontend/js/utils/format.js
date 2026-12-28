/**
 * Formatting utility functions for ClipperAI
 */

/**
 * Format duration in seconds to "MM:SS" or "HH:MM:SS"
 * @param {number} seconds
 * @returns {string}
 */
export function formatDuration(seconds) {
  if (seconds === null || seconds === undefined || isNaN(seconds)) {
    return '0:00';
  }
  const sec = Math.max(0, Math.floor(seconds));
  const hrs = Math.floor(sec / 3600);
  const mins = Math.floor((sec % 3600) / 60);
  const remainingSecs = sec % 60;

  const paddedMins = hrs > 0 ? String(mins).padStart(2, '0') : String(mins);
  const paddedSecs = String(remainingSecs).padStart(2, '0');

  if (hrs > 0) {
    return `${hrs}:${paddedMins}:${paddedSecs}`;
  }
  return `${paddedMins}:${paddedSecs}`;
}

/**
 * Format timestamp (like formatDuration, but guarantees MM:SS minimum format)
 * @param {number} seconds
 * @returns {string}
 */
export function formatTimestamp(seconds) {
  return formatDuration(seconds);
}

/**
 * Format file size in bytes into human-readable string (KB, MB, GB)
 * @param {number} bytes
 * @returns {string}
 */
export function formatFileSize(bytes) {
  if (!bytes || bytes <= 0 || isNaN(bytes)) {
    return '0 B';
  }
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  const i = Math.floor(Math.log(bytes) / Math.log(1024));
  const formatted = (bytes / Math.pow(1024, i)).toFixed(i === 0 ? 0 : 1);
  return `${formatted} ${units[i] || 'B'}`;
}

/**
 * Format date string into human-readable date format (e.g. "Nov 9, 2026")
 * @param {string|Date} isoString
 * @returns {string}
 */
export function formatDate(isoString) {
  if (!isoString) return '';
  try {
    const date = new Date(isoString);
    if (isNaN(date.getTime())) return String(isoString);
    return date.toLocaleDateString('en-US', {
      month: 'short',
      day: 'numeric',
      year: 'numeric'
    });
  } catch {
    return String(isoString);
  }
}

/**
 * Format transfer speed (bytes per second)
 * @param {number} bytesPerSecond
 * @returns {string}
 */
export function formatSpeed(bytesPerSecond) {
  if (!bytesPerSecond || bytesPerSecond <= 0 || isNaN(bytesPerSecond)) {
    return '0 KB/s';
  }
  return `${formatFileSize(bytesPerSecond)}/s`;
}

/**
 * Truncate long text with ellipsis
 * @param {string} text
 * @param {number} maxLength
 * @returns {string}
 */
export function truncateText(text, maxLength = 80) {
  if (!text) return '';
  if (text.length <= maxLength) return text;
  return `${text.slice(0, maxLength).trim()}...`;
}
