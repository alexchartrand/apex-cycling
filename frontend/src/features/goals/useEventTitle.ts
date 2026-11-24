import { useTranslation } from "react-i18next";
import { raceTime } from "../../i18n/format";
import { useFormat } from "../../i18n/useFormat";
import { formatRecordTime } from "../records/timeInput";
import type { StandardEventKey } from "../records/types";
import { distanceKeyOf } from "../running/distances";

/**
 * How a goal's event reads — "1 km · Standing start" or "Half marathon" —
 * and its time ("1:08.500" on the track, "1:32:05" for a run).
 */
export function useEventTitle() {
  const { t: tr } = useTranslation("records");
  const { t: trun } = useTranslation("running");
  const fmt = useFormat();
  return {
    title(eventKey: string, startType: string | null): string {
      const run = distanceKeyOf(eventKey);
      if (run) return trun(`distances.${run}`);
      const event = tr(`events.${eventKey as StandardEventKey}`);
      return startType === "standing" || startType === "flying" ? `${event} · ${tr(`startTypes.${startType}`)}` : event;
    },
    time(eventKey: string, ms: number): string {
      return distanceKeyOf(eventKey) ? raceTime(ms / 1000) : formatRecordTime(ms, fmt);
    },
  };
}
