import {
  format,
  isToday,
  isYesterday,
  isThisWeek,
  formatDistanceToNowStrict,
} from "date-fns";

/**
 * Format a timestamp for the conversation list (Frontend Spec §4.1):
 * - Same day: "10:42" (24-hour)
 * - Yesterday: "Yesterday"
 * - This week: weekday name "Monday"
 * - Older: "DD/MM/YYYY"
 */
export function formatConversationTime(dateString: string): string {
  const date = new Date(dateString);
  if (isToday(date)) return format(date, "HH:mm");
  if (isYesterday(date)) return "Yesterday";
  if (isThisWeek(date)) return format(date, "EEEE");
  return format(date, "dd/MM/yyyy");
}

/**
 * Format a timestamp for message bubbles:
 * - Always shows "HH:mm"
 */
export function formatMessageTime(dateString: string): string {
  return format(new Date(dateString), "HH:mm");
}

/**
 * Date separator label between message groups (Frontend Spec §4.2):
 * - Same day: "Today"
 * - Yesterday: "Yesterday"
 * - Older: "15 June 2024"
 */
export function formatDateSeparator(dateString: string): string {
  const date = new Date(dateString);
  if (isToday(date)) return "Today";
  if (isYesterday(date)) return "Yesterday";
  return format(date, "d MMMM yyyy");
}

/** "2 minutes ago" / "5 hours ago" — for presence display. */
export function formatLastSeen(dateString: string | null): string {
  if (!dateString) return ""; // hidden by privacy settings — caller handles null
  const date = new Date(dateString);
  return `last seen ${formatDistanceToNowStrict(date, { addSuffix: true })}`;
}

/**
 * Whether two consecutive messages are "grouped" (same sender, within 5 min).
 * Per Frontend Spec §4.2 grouping rules.
 */
export function areMessagesGrouped(
  currentTimestamp: string,
  previousTimestamp: string,
  sameSender: boolean,
): boolean {
  if (!sameSender) return false;
  const diff =
    Math.abs(
      new Date(currentTimestamp).getTime() -
        new Date(previousTimestamp).getTime(),
    ) / 60_000;
  return diff <= 5;
}
