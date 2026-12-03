export function formatApiError(error: unknown, fallback = 'The request failed. Check the values and try again.'): string {
  if (typeof error !== 'object' || error === null) return fallback;
  const value = error as { message?: unknown; response?: { data?: { detail?: unknown } } };
  const detail = value.response?.data?.detail;
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) {
    const messages = detail.flatMap((item: unknown) => {
      if (typeof item !== 'object' || item === null) return [];
      const problem = item as { loc?: unknown; msg?: unknown };
      if (typeof problem.msg !== 'string') return [];
      const field = Array.isArray(problem.loc) ? problem.loc.filter((part: unknown) => part !== 'body').join(' › ') : '';
      return [`${field ? `${field}: ` : ''}${problem.msg}`];
    });
    if (messages.length) return messages.join('\n');
  }
  if (typeof detail === 'object' && detail !== null && 'message' in detail && typeof detail.message === 'string') return detail.message;
  return typeof value.message === 'string' ? value.message : fallback;
}

export async function formatApiResponseError(response: Response, fallback: string): Promise<string> {
  try {
    const data: unknown = await response.json();
    return formatApiError({ response: { data } }, fallback);
  } catch {
    return fallback;
  }
}

export function formatVersionCalendarError(message: string, metricName: string): string {
  if (!/historical calendar.*unavailable/i.test(message)) return message;
  return `This timetable version has no saved historical calendar, so ${metricName} cannot verify its period times. Select a version with an available calendar, or create a new timetable after configuring its calendar.`;
}
