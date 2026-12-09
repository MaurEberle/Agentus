import type { TableCheck, TableFile } from '@/modules/models/model';

export function tableKey(table: TableFile): string {
  return `${table.repo}:${table.path}`;
}

/** The chosen table file: the one picked, else the first offered (the backend ranks them). */
export function pickTable(check: TableCheck | undefined, picked: string | null): TableFile | null {
  const tables = check?.needsTable ? check.tables : [];
  return tables.find((table) => tableKey(table) === picked) ?? tables[0] ?? null;
}

/** Install or repair is refused: the file never loads, or it needs a table none of the files fits. */
export function tableBlocks(check: TableCheck | undefined): boolean {
  return Boolean(check?.problem || (check?.needsTable && check.tables.length === 0));
}
