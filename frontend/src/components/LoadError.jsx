import EmptyState from "./EmptyState";

// The server couldn't be reached or failed. Not the same as "there is nothing here".
export default function LoadError({ onRetry }) {
  return (
    <div className="card">
      <EmptyState icon="alert" title="Couldn't load this page"
        action={<button type="button" className="btn btn-primary btn-sm" onClick={onRetry || (() => window.location.reload())}>Try again</button>}>
        Check your connection and that the server is running.
      </EmptyState>
    </div>
  );
}
