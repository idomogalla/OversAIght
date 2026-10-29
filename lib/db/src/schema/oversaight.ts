import { createInsertSchema } from "drizzle-zod";
import { z } from "zod/v4";
import {
  date,
  index,
  jsonb,
  pgTable,
  text,
  timestamp,
  uuid,
} from "drizzle-orm/pg-core";

export const oversaightReportsTable = pgTable(
  "oversaight_reports",
  {
    id: text("id").primaryKey(),
    issuerName: text("issuer_name").notNull(),
    issuerKey: text("issuer_key").notNull(),
    agencyName: text("agency_name").notNull(),
    reportDate: date("report_date", { mode: "string" }),
    publicationDate: date("publication_date", { mode: "string" }),
    documentType: text("document_type").notNull(),
    documentLabel: text("document_label").notNull(),
    sourceFileName: text("source_file_name").notNull(),
    sourceUrl: text("source_url").notNull(),
    annotationState: text("annotation_state").notNull(),
    recordData: jsonb("record_data").$type<Record<string, unknown>>().notNull(),
    importedAt: timestamp("imported_at", { withTimezone: true })
      .notNull()
      .defaultNow(),
  },
  (table) => [
    index("oversaight_reports_issuer_idx").on(table.issuerKey),
    index("oversaight_reports_report_date_idx").on(table.reportDate),
  ],
);

export const oversaightReviewDecisionsTable = pgTable(
  "oversaight_review_decisions",
  {
    itemId: text("item_id").primaryKey(),
    reportId: text("report_id")
      .notNull()
      .references(() => oversaightReportsTable.id, { onDelete: "cascade" }),
    itemType: text("item_type").notNull(),
    decision: text("decision").notNull(),
    note: text("note"),
    reviewedAt: timestamp("reviewed_at", { withTimezone: true })
      .notNull()
      .defaultNow(),
  },
  (table) => [index("oversaight_review_report_idx").on(table.reportId)],
);

export const oversaightWorkflowRunsTable = pgTable(
  "oversaight_workflow_runs",
  {
    id: uuid("id").primaryKey().defaultRandom(),
    reportId: text("report_id")
      .notNull()
      .references(() => oversaightReportsTable.id, { onDelete: "cascade" }),
    decision: text("decision").notNull(),
    reason: text("reason").notNull(),
    sourceMode: text("source_mode").notNull(),
    stages: jsonb("stages").$type<Record<string, unknown>[]>().notNull(),
    createdAt: timestamp("created_at", { withTimezone: true })
      .notNull()
      .defaultNow(),
  },
  (table) => [index("oversaight_runs_report_idx").on(table.reportId)],
);

export const oversaightActivityTable = pgTable(
  "oversaight_activity",
  {
    id: uuid("id").primaryKey().defaultRandom(),
    reportId: text("report_id").references(() => oversaightReportsTable.id, {
      onDelete: "set null",
    }),
    label: text("label").notNull(),
    detail: text("detail").notNull(),
    kind: text("kind").notNull(),
    createdAt: timestamp("created_at", { withTimezone: true })
      .notNull()
      .defaultNow(),
  },
  (table) => [index("oversaight_activity_created_idx").on(table.createdAt)],
);

export const insertOversaightReportSchema = createInsertSchema(
  oversaightReportsTable,
).omit({ importedAt: true });
export const insertOversaightReviewDecisionSchema = createInsertSchema(
  oversaightReviewDecisionsTable,
).omit({ reviewedAt: true });
export const insertOversaightWorkflowRunSchema = createInsertSchema(
  oversaightWorkflowRunsTable,
).omit({ id: true, createdAt: true });
export const insertOversaightActivitySchema = createInsertSchema(
  oversaightActivityTable,
).omit({ id: true, createdAt: true });

export type InsertOversaightReport = z.infer<
  typeof insertOversaightReportSchema
>;
export type OversaightReport = typeof oversaightReportsTable.$inferSelect;
export type OversaightReviewDecision =
  typeof oversaightReviewDecisionsTable.$inferSelect;
export type OversaightWorkflowRun =
  typeof oversaightWorkflowRunsTable.$inferSelect;
export type OversaightActivity = typeof oversaightActivityTable.$inferSelect;
