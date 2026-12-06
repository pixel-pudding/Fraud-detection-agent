/** Turning the system's vocabulary into words a visitor already knows.
 *
 * The walkthrough is shown to people who have not read the code, so every
 * label here is the plain version; the technical term is kept beside it in
 * small type rather than dropped, so nobody is misled about what the system
 * actually calls things.
 */
import { money } from "../api";

const EXACT: Record<string, string> = {
  "accounts.account_type": "Account type on file",
  "accounts.risk_tier": "Risk tier on file",
  "accounts.country": "Country on file",
  "kyc.verification_status": "Identity check status",
  "complaints.claimant_type": "Who raised the complaint",
  "sum_amount_cents(incoming)": "Total money in",
  "sum_amount_cents(outgoing)": "Total money out",
  "count_txns(both)": "Number of transfers",
  "count_txns(incoming)": "Transfers in",
  "count_txns(outgoing)": "Transfers out",
  "max_amount_cents(outgoing)": "Largest single transfer out",
  "distinct_counterparties(incoming)": "How many different senders",
  "distinct_counterparties(both)": "How many people it dealt with",
  "structural_risk_indicator": "Overall risk opinion",
  "case_conclusion": "Final conclusion",
};

const TYPOLOGY: Record<string, string> = {
  fan_in: "Pattern: money gathered in from many sources",
  fan_out: "Pattern: money scattered out to many people",
  smurfing: "Pattern: deposits kept under the reporting limit",
  rapid_movement: "Pattern: money passed straight through",
  shared_device: "Pattern: several accounts on one device",
};

export function plainClaim(predicate: string): string {
  if (EXACT[predicate]) return EXACT[predicate];

  const typology = predicate.match(/^typology\(([a-z_]+)\)$/);
  if (typology) return TYPOLOGY[typology[1]] ?? `Pattern: ${typology[1].replace(/_/g, " ")}`;

  const device = predicate.match(/^shared_device\((.+)\)$/);
  if (device) return "Shares a device with another account";

  const pass = predicate.match(/^pass_through_within_(\d+)h$/);
  if (pass) return `Money left within ${pass[1]} hours of arriving`;

  const feature = predicate.match(/^feature:(.+)$/);
  if (feature) return "Risk input · " + (EXACT[feature[1]] ?? feature[1]).toLowerCase();

  return predicate.replace(/_/g, " ");
}

export function plainValue(value: unknown, predicate: string): string {
  if (value === null || value === undefined) return "";
  if (typeof value === "number")
    return predicate.includes("amount_cents") ? money(value) : value.toLocaleString("en-US");
  if (typeof value === "boolean") return value ? "yes" : "no";
  if (typeof value === "object") return "";
  return String(value);
}

/** Verifier explanations are precise and unreadable. These are the same facts. */
export function plainReason(verdict: string | null, explanation: string,
                            citationReason: string, predicate = ""): string {
  // Verifier explanations carry integer cents. The card above shows dollars,
  // so the two must agree or the screen contradicts itself.
  const amount = (raw: string) =>
    predicate.includes("amount_cents")
      ? money(Number(raw))
      : Number(raw).toLocaleString("en-US");
  if (citationReason && citationReason.includes("did not contribute"))
    return "the records it pointed at are not the ones behind the number";
  if (!verdict) return "";
  if (verdict === "DISPUTED")
    return "the bank's own records contradict each other here";
  const mismatch = explanation.match(/expected ([\d.-]+), observed ([\d.-]+)/);
  if (mismatch) return `it said ${amount(mismatch[1])}, the records say ${amount(mismatch[2])}`;
  if (explanation.includes("not found") || explanation.includes("does not exist"))
    return "it cited a record that does not exist";
  if (explanation.includes("window")) return "it used the wrong stretch of time";
  if (explanation.includes("not satisfied") || explanation.includes("detector"))
    return "the pattern it claimed is not in the records";
  if (explanation.toLowerCase().includes("supporting"))
    return "it rests on claims that are not in the file";
  return explanation.slice(0, 90);
}
