import type { ButtonHTMLAttributes, ReactNode } from 'react';

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: 'primary' | 'secondary' | 'quiet';
};

export function Button({ variant = 'secondary', className = '', children, ...props }: ButtonProps) {
  return (
    <button className={`button button-${variant} ${className}`.trim()} {...props}>
      {children}
    </button>
  );
}

export function Card({ className = '', children }: { className?: string; children: ReactNode }) {
  return <section className={`card ${className}`.trim()}>{children}</section>;
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: ReactNode;
}) {
  return (
    <div className="empty-state">
      <div className="empty-state-mark" aria-hidden="true">
        <span />
        <span />
        <span />
      </div>
      <h3>{title}</h3>
      <p>{description}</p>
      {action}
    </div>
  );
}

export function ErrorState({ message }: { message: string }) {
  return (
    <div className="error-state" role="alert">
      <span className="error-icon" aria-hidden="true">
        !
      </span>
      <span>{message}</span>
    </div>
  );
}

export function JobIndicator({
  status,
  progress,
}: {
  status: 'queued' | 'running' | 'succeeded' | 'failed' | 'cancelled';
  progress: number | null;
}) {
  const labels = {
    queued: 'En cola',
    running: 'En curso',
    succeeded: 'Completado',
    failed: 'Fallido',
    cancelled: 'Cancelado',
  };
  const determinateProgress =
    progress === null || !Number.isFinite(progress) ? null : Math.max(0, Math.min(100, progress));

  return (
    <div className={`job-indicator job-${status}`} role="status">
      {status === 'running' && <span className="spinner" aria-hidden="true" />}
      <span>{labels[status]}</span>
      {determinateProgress !== null && (
        <div
          className="progress-track"
          role="progressbar"
          aria-label="Progreso del trabajo"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={determinateProgress}
        >
          <span style={{ width: `${determinateProgress}%` }} />
        </div>
      )}
    </div>
  );
}

export type DataColumn<Row> = {
  key: string;
  header: string;
  render: (row: Row) => ReactNode;
};

export function DataTable<Row extends { id: string }>({
  columns,
  rows,
  emptyTitle,
  emptyDescription,
}: {
  columns: DataColumn<Row>[];
  rows: Row[];
  emptyTitle: string;
  emptyDescription: string;
}) {
  if (rows.length === 0) {
    return (
      <Card>
        <EmptyState title={emptyTitle} description={emptyDescription} />
      </Card>
    );
  }

  return (
    <div className="table-wrap">
      <table className="data-table">
        <thead>
          <tr>
            {columns.map((column) => (
              <th key={column.key} scope="col">
                {column.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.id}>
              {columns.map((column) => (
                <td key={column.key}>{column.render(row)}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
