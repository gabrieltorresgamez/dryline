export function duration(seconds: number): string {
  const minutes = Math.round(seconds / 60);
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  if (!hours) return `${rest} min`;
  return rest ? `${hours} h ${rest} min` : `${hours} h`;
}

export function kilometres(metres: number): string {
  return `${Math.round(metres / 1000)} km`;
}

/** "09:00" plus seconds, on the same day. */
export function clockAfter(time: string, seconds: number): string {
  const [hours = 0, minutes = 0] = time.split(":").map(Number);
  const total = hours * 60 + minutes + Math.round(seconds / 60);
  return `${String(Math.floor(total / 60)).padStart(2, "0")}:${String(total % 60).padStart(2, "0")}`;
}

export function dayName(date: string): string {
  return new Date(`${date}T12:00`).toLocaleDateString("en-GB", {
    weekday: "short",
    day: "numeric",
    month: "short",
  });
}

export function isoDate(day: Date): string {
  const month = String(day.getMonth() + 1).padStart(2, "0");
  return `${day.getFullYear()}-${month}-${String(day.getDate()).padStart(2, "0")}`;
}

/** Today if it is a Saturday, otherwise the next one. */
export function nextSaturday(today: Date): string {
  const day = new Date(today);
  day.setDate(day.getDate() + ((6 - day.getDay() + 7) % 7));
  return isoDate(day);
}
