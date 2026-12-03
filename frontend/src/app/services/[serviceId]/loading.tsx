// Display a pending state while the selected service page loads.
export default function Loading() {
  return (
    <main className="mx-auto max-w-5xl p-6">
      <p role="status">Loading service…</p>
    </main>
  );
}
