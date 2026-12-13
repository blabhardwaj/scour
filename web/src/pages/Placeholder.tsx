export function Placeholder({ title }: { title: string }) {
  return (
    <div className="mx-auto max-w-[1124px]">
      <h1 className="m-0 text-2xl font-semibold">{title}</h1>
      <p className="mt-1 text-muted">Not built yet.</p>
    </div>
  );
}
