/** SQLite devuelve las fechas en UTC sin zona: se marcan como UTC para mostrarlas en hora local. */
export function parseServiceDate(value: string): Date {
  return new Date(/(Z|[+-]\d\d:\d\d)$/.test(value) ? value : `${value}Z`);
}

export function formatServiceDateTime(value: string): string {
  return parseServiceDate(value).toLocaleString('es');
}
