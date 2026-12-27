import { useEffect, useState } from "react";
import { type PublicState, request, timezone } from "./model";
import { Brand, Busy, Center, LocalTime, Offline } from "./shared";
export default function PublicPage() {
  const [data, set] = useState<PublicState | null>(null);
  const [error, report] = useState(false);
  useEffect(() => {
    let active = true;
    const load = () =>
      request<PublicState>("public", undefined, AbortSignal.timeout(10000))
        .then((result) => {
          if (active) {
            set(result);
            report(false);
          }
        })
        .catch(() => {
          if (active) report(true);
        });
    load();
    const timer = setInterval(load, 30000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, []);
  if (error)
    return <Offline error="Current status is unknown." retry={() => window.location.reload()} />;
  if (!data)
    return (
      <Center>
        <Busy />
        Loading status…
      </Center>
    );
  const names = new Map<string, number>();
  return (
    <main className="wrap public">
      <Brand href="./status" />
      <h1>Service status</h1>
      <p>Times shown in {timezone}</p>
      {data.sites.length ? (
        data.sites.map((site) => {
          // Public snapshots intentionally omit private IDs. Display names can repeat.
          const occurrence = (names.get(site.name) ?? 0) + 1;
          names.set(site.name, occurrence);
          return (
            <section key={JSON.stringify([site.name, occurrence])} className="panel">
              <div className="panel-head">
                <h2>{site.name}</h2>
                <strong>{site.status}</strong>
              </div>
              {site.incidents.length ? (
                site.incidents.map((event) => (
                  <div key={event.opened_at} className="public-row">
                    <p>{event.summary}</p>
                    <span>
                      <LocalTime value={event.opened_at} /> →{" "}
                      <LocalTime value={event.closed_at} empty="Open" />
                    </span>
                  </div>
                ))
              ) : (
                <p className="empty">No incidents reported.</p>
              )}
            </section>
          );
        })
      ) : (
        <p className="empty panel">No sites have been shared.</p>
      )}
    </main>
  );
}
