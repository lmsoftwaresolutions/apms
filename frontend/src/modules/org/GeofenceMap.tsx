import { useEffect, useRef } from "react";
import "leaflet/dist/leaflet.css";

type Props = {
  latitude: number;
  longitude: number;
  radiusM: number;
  onPick: (latitude: number, longitude: number) => void;
};

export function GeofenceMap({ latitude, longitude, radiusM, onPick }: Props) {
  const holder = useRef<HTMLDivElement>(null);
  const onPickRef = useRef(onPick);
  onPickRef.current = onPick;

  useEffect(() => {
    const node = holder.current;
    if (!node) return;
    let cancelled = false;
    let map: { remove: () => void } | null = null;

    void import("leaflet").then((leaflet) => {
      if (cancelled || !holder.current) return;
      const next = leaflet.map(holder.current, { scrollWheelZoom: false }).setView([latitude, longitude], 16);
      leaflet
        .tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
          attribution: "&copy; OpenStreetMap",
          maxZoom: 19,
        })
        .addTo(next);
      leaflet.circle([latitude, longitude], {
        radius: radiusM,
        color: "#1d4e89",
        fillColor: "#1d4e89",
        fillOpacity: 0.15,
      }).addTo(next);
      next.on("click", (event) => {
        onPickRef.current(event.latlng.lat, event.latlng.lng);
      });
      map = next;
    });

    return () => {
      cancelled = true;
      map?.remove();
    };
  }, [latitude, longitude, radiusM]);

  return (
    <div
      ref={holder}
      style={{ height: "320px", width: "100%", borderRadius: "8px", overflow: "hidden" }}
      aria-label="Geofence map"
    />
  );
}
