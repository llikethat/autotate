export function StatusLine({ service, status }: { service: string; status: string }) {
  return (
    <p>
      {service}: {status}
    </p>
  );
}
