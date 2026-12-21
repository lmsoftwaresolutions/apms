import { useEffect, useRef } from "react";
import "leaflet/dist/leaflet.css";

type Props = {
  latitude?: number;
  longitude?: number;
  radiusM: number;
  onPick: (latitude: number, longitude: number) => void;
};

// Default map view centers on India when no coordinates are configured yet,
// so the map is always visible and the user can click to pick a location.
const DEFAULT_LAT = 20.5937;
const DEFAULT_LON = 78.9629;

export function GeofenceMap({ latitude, longitude, radiusM, onPick }: Props) {
  const holder = useRef<HTMLDivElement>(null);
  const onPickRef = useRef(onPick);
  onPickRef.current = onPick;

  const centerLat = latitude ?? DEFAULT_LAT;
  const centerLon = longitude ?? DEFAULT_LON;

  useEffect(() => {
    const node = holder.current;
    if (!node) return;
    let cancelled = false;
    let map: { remove: () => void } | null = null;

    void import("leaflet").then((leaflet) => {
      if (cancelled || !holder.current) return;
      const next = leaflet.map(holder.current, { scrollWheelZoom: false }).setView([centerLat, centerLon], 16);
      leaflet
        .tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
          attribution: "&copy; OpenStreetMap",
          maxZoom: 19,
        })
        .addTo(next);
      leaflet.circle([centerLat, centerLon], {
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
  }, [centerLat, centerLon, radiusM]);

  return (
    <div
      ref={holder}
      style={{ height: "320px", width: "100%", borderRadius: "8px", overflow: "hidden" }}
      aria-label="Geofence map"
    />
  );
}
