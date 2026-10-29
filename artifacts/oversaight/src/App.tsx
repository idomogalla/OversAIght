import { type ReactNode, useState } from 'react';
import { QueryClient, QueryClientProvider, useQueryClient } from '@tanstack/react-query';
import { Link, Route, Switch, useLocation, useParams, Router as WouterRouter } from 'wouter';
import {
  Activity, ArrowDownRight, ArrowRight, ArrowUpRight, Bell, BookOpen, Check,
  CheckCheck, ChevronRight, CircleAlert, Clock3, FileCheck2, FileSearch,
  FileText, Fingerprint, GitBranch, ListChecks, Menu, RefreshCw, Search,
  ShieldCheck, Sparkles, X,
} from 'lucide-react';
import {
  getGetDashboardQueryKey, getGetReportQueryKey, getListAlertsQueryKey,
  getListReportsQueryKey, getListReviewQueueQueryKey, useGetDashboard,
  useGetReport, useHealthCheck, useListAlerts, useListReports,
  useListReviewQueue, useReviewQueueItem, useRunReportWorkflow,
} from '@workspace/api-client-react';
import type { Alert, ReviewQueueItem, WorkflowRun } from '@workspace/api-client-react';
import { ErrorBoundary } from '@/components/error-boundary';
import { Toaster } from '@/components/ui/toaster';
import { TooltipProvider } from '@/components/ui/tooltip';
import NotFound from '@/pages/not-found';
import './index.css';

const queryClient = new QueryClient();
const navItems = [
  { href: '/', label: 'Overview', icon: Activity },
  { href: '/reports', label: 'Reports', icon: FileText },
  { href: '/review', label: 'Review queue', icon: ListChecks },
  { href: '/alerts', label: 'Alerts', icon: Bell },
];

function Shell({ children }: { children: ReactNode }) {
  const [location] = useLocation();
  const health = useHealthCheck();
  const dashboard = useGetDashboard();
  const [mobileOpen, setMobileOpen] = useState(false);
  const pending = dashboard.data?.pendingReviewCount;
  return (
    <div className="app-shell">
      <aside className="sidebar">
        <Link href="/" className="brand" data-testid="link-brand">
          <span className="brand-mark">O</span>
          <span><span className="brand-name">OversAIght</span><span className="brand-sub">Credit analysis desk</span></span>
        </Link>
        <div className="nav-label">Workspace</div>
        <nav className="nav-group" aria-label="Main navigation">
          {navItems.map(({ href, label, icon: Icon }) => (
            <Link key={href} href={href} className={`nav-link ${location === href || (href !== '/' && location.startsWith(href)) ? 'active' : ''}`} data-testid={`link-nav-${label.toLowerCase().replaceAll(' ', '-')}`}>
              <Icon size={16} strokeWidth={1.8} /><span>{label}</span>
              {href === '/review' && pending ? <span className="nav-count">{pending}</span> : null}
            </Link>
          ))}
        </nav>
        {mobileOpen ? <div className="mobile-menu">Navigation is available in the row above.</div> : null}
        <div className="sidebar-foot">
          <div className="desk-state"><span className="pulse-dot" />{health.isError ? 'API connection issue' : health.isLoading ? 'Checking desk status' : 'Review desk online'}</div>
          Pilot workspace · manual seed set<br />Evidence always stays in context.
        </div>
      </aside>
      <div className="main-area">
        <header className="topbar">
          <div className="crumb">Research operations <ChevronRight size={12} style={{ verticalAlign: 'middle', margin: '0 5px' }} /> <strong style={{ color: 'hsl(var(--foreground))' }}>OversAIght</strong></div>
          <div className="top-right"><span className="environment-pill"><span className="pulse-dot" /> PILOT / REVIEW REQUIRED</span><span>Analyst desk</span></div>
        </header>
        <main>{children}</main>
      </div>
    </div>
  );
}

function PageHeading({ eyebrow, title, description, action }: { eyebrow: string; title: string; description?: string; action?: ReactNode }) {
  return <div className="page-head"><div><div className="eyebrow">{eyebrow}</div><h1 className="page-title">{title}</h1>{description && <p className="page-subtitle">{description}</p>}</div>{action}</div>;
}

function LoadingBlock({ rows = 4 }: { rows?: number }) {
  return <div className="panel"><div className="panel-body">{Array.from({ length: rows }, (_, i) => <div className="skeleton-row" key={i}><div className="skeleton" style={{ width: `${35 + (i % 3) * 17}%` }} /><div className="skeleton" style={{ width: `${70 - (i % 2) * 18}%` }} /></div>)}</div></div>;
}

function ErrorBlock({ retry, message = 'The desk could not retrieve this data.' }: { retry: () => void; message?: string }) {
  return <div className="panel error-state"><CircleAlert size={22} style={{ margin: '0 auto 8px' }} /><div>{message}</div><button className="button" onClick={retry} style={{ marginTop: 13 }} data-testid="button-retry"><RefreshCw size={13} /> Try again</button></div>;
}

function EmptyState({ title, detail, icon = FileSearch }: { title: string; detail: string; icon?: typeof FileSearch }) {
  const Icon = icon;
  return <div className="empty-state"><div className="empty-mark"><Icon size={18} /></div><strong style={{ color: 'hsl(var(--foreground))' }}>{title}</strong><div style={{ marginTop: 6 }}>{detail}</div></div>;
}

function DateLabel({ value }: { value?: string | null }) {
  if (!value) return <>Undated</>;
  const date = new Date(value);
  return <>{Number.isNaN(date.getTime()) ? value : date.toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' })}</>;
}

function DecisionBadge({ decision }: { decision?: string | null }) {
  const decisionText = (decision || 'pending_review').replaceAll('_', ' ');
  const cls = decision === 'approved' ? 'approved' : decision === 'blocked' ? 'high' : decision === 'review' || decision === 'retry' ? 'warning' : 'pending';
  return <span className={`status ${cls}`}>{decisionText}</span>;
}

function ReportRow({ report }: { report: { id: string; issuerName: string; agencyName: string; reportDate?: string | null; documentLabel: string; ratingEventCount: number; observationCount: number; pendingReviewCount: number; latestDecision?: string | null } }) {
  return <Link href={`/reports/${report.id}`} className="report-row" data-testid={`link-report-${report.id}`}>
    <div className="report-glyph"><FileText size={17} /></div>
    <div className="row-main">
      <div className="row-title">{report.issuerName} <span style={{ color: 'hsl(var(--muted-foreground))', fontWeight: 500 }}>· {report.documentLabel}</span></div>
      <div className="row-meta"><span>{report.agencyName}</span><span>·</span><DateLabel value={report.reportDate} /></div>
    </div>
    <div className="row-tail"><span>{report.observationCount} obs.</span><DecisionBadge decision={report.latestDecision} /></div>
  </Link>;
}

function Dashboard() {
  const query = useGetDashboard();
  const data = query.data;
  if (query.isLoading) return <div className="page"><PageHeading eyebrow="Desk overview" title="Good morning, analyst." description="A clear view of what is moving through the review desk." /><LoadingBlock rows={5} /></div>;
  if (query.isError || !data) return <div className="page"><PageHeading eyebrow="Desk overview" title="Workspace overview" /><ErrorBlock retry={() => query.refetch()} /></div>;
  return <div className="page">
    <PageHeading eyebrow="Desk overview · 06 pilot reports" title="Good morning, analyst." description="A clear view of what is moving through the review desk." action={<Link href="/reports" className="button primary" data-testid="button-browse-reports"><FileSearch size={14} /> Browse reports <ArrowRight size={14} /></Link>} />
    <div className="metrics-grid">
      <Metric label="Reports in library" value={data.reportCount} note="Across three issuer groups" icon={<BookOpen size={15} />} />
      <Metric label="Awaiting human review" value={data.pendingReviewCount} note="All seeded items remain pending" icon={<Clock3 size={15} />} accent />
      <Metric label="Evidence-backed alerts" value={data.alertCount} note="Each alert retains source context" icon={<Bell size={15} />} />
      <Metric label="Quality runs completed" value={data.completedRunCount} note="Deterministic checks, not AI extraction" icon={<CheckCheck size={15} />} />
    </div>
    <div className="dashboard-grid">
      <div>
        <section className="panel">
          <div className="panel-head"><div><h2 className="panel-title">Workflow pipeline</h2><div className="panel-kicker">Five review stages · sourced from quality checks</div></div><span className="status info">LIVE COUNTS</span></div>
          <div className="pipeline">{data.pipeline.map((stage, index) => <div className="pipeline-step" key={stage.key}><div className="step-index">0{index + 1}</div><div className="step-name">{stage.label}</div><div className="step-count">{stage.count} items · {stage.status.replaceAll('_', ' ')}</div></div>)}</div>
        </section>
        <section className="panel" style={{ marginTop: 15 }}>
          <div className="panel-head"><div><h2 className="panel-title">Recent reports</h2><div className="panel-kicker">Latest items added to the library</div></div><Link className="text-link" href="/reports">View library <ArrowRight size={12} /></Link></div>
          <div className="panel-body">{data.recentReports.length ? data.recentReports.map((report) => <ReportRow key={report.id} report={report} />) : <EmptyState title="No reports yet" detail="Reports will appear here when added to the pilot library." />}</div>
        </section>
      </div>
      <div>
        <section className="panel">
          <div className="panel-head"><div><h2 className="panel-title">Attention points</h2><div className="panel-kicker">Alerts that need context, not assumptions</div></div><Link className="text-link" href="/alerts">All alerts <ArrowRight size={12} /></Link></div>
          <div className="panel-body">{data.alertHighlights.length ? data.alertHighlights.slice(0, 3).map((alert) => <AlertMini alert={alert} key={alert.id} />) : <EmptyState title="No active alerts" detail="New evidence-backed alerts will show up here." icon={ShieldCheck} />}</div>
        </section>
        <section className="panel" style={{ marginTop: 15 }}>
          <div className="panel-head"><div><h2 className="panel-title">Recent activity</h2><div className="panel-kicker">A traceable record of desk actions</div></div><Activity size={15} color="hsl(var(--muted-foreground))" /></div>
          <div className="panel-body">{data.recentActivity.length ? data.recentActivity.slice(0, 5).map((item) => <div className="activity-item" key={item.id}><div className="activity-icon"><Activity size={13} /></div><div><div className="activity-label">{item.label}</div><div className="activity-detail">{item.detail}</div></div><span className="activity-time"><DateLabel value={item.createdAt} /></span></div>) : <EmptyState title="No activity recorded" detail="Workflow and review actions will appear here." icon={Activity} />}</div>
        </section>
      </div>
    </div>
    <div className="scope-note" style={{ marginTop: 15 }}><strong>Scope discipline.</strong> Period, duration, fiscal-year end, currency basis, and credit-versus-green-bond scope remain explicit. Sample observations are manually seeded for pilot quality checks; AI extraction is not implemented.</div>
  </div>;
}

function Metric({ label, value, note, icon, accent }: { label: string; value: number; note: string; icon: ReactNode; accent?: boolean }) {
  return <div className="metric-card"><div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}><span className="metric-label">{label}</span><span style={{ color: accent ? 'hsl(var(--accent))' : 'hsl(var(--primary))' }}>{icon}</span></div><div className="metric-value">{value.toLocaleString()}</div><div className="metric-note">{note}</div></div>;
}

function AlertMini({ alert }: { alert: Alert }) {
  return <div className="alert-line"><span className={`status ${alert.severity}`}>{alert.severity}</span><div className="alert-title">{alert.title}</div><div className="alert-desc">{alert.issuerName} · {alert.description}</div></div>;
}

function Reports() {
  const [search, setSearch] = useState('');
  const query = useListReports(search.trim() ? { search: search.trim() } : undefined, { query: { queryKey: getListReportsQueryKey(search.trim() ? { search: search.trim() } : undefined) } });
  return <div className="page">
    <PageHeading eyebrow="Source library" title="Reports" description="Browse the source reports and inspect the evidence attached to each item." />
    <div className="table-tools"><label className="search-wrap"><Search size={15} /><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search issuer, agency, or report..." aria-label="Search reports" data-testid="input-search-reports" />{search && <button aria-label="Clear search" className="button subtle" style={{ padding: 3, border: 0 }} onClick={() => setSearch('')} data-testid="button-clear-search"><X size={13} /></button>}</label><span className="list-summary">{query.data?.length ?? '—'} RECORDS</span></div>
    {query.isLoading ? <LoadingBlock rows={5} /> : query.isError ? <ErrorBlock retry={() => query.refetch()} /> :
      <section className="panel report-list">{query.data?.length ? query.data.map((report) => <ReportRow key={report.id} report={report} />) : <EmptyState title={search ? 'No matching reports' : 'The library is empty'} detail={search ? 'Try a different issuer or agency name.' : 'Reports added to the pilot set will be listed here.'} />}</section>}
    <div className="scope-note" style={{ marginTop: 14 }}>Six pilot reports spanning <strong>Morixe, Grimoldi, and Termoeléctrica</strong>. Reports are referenceable source material; observations and rating events remain pending analyst review.</div>
  </div>;
}

function ReportDetailPage() {
  const params = useParams<{ reportId: string }>();
  const id = params.reportId || '';
  const query = useGetReport(id, { query: { enabled: Boolean(id), queryKey: getGetReportQueryKey(id) } });
  const runMutation = useRunReportWorkflow();
  const client = useQueryClient();
  const [notice, setNotice] = useState('');
  if (query.isLoading) return <div className="page"><PageHeading eyebrow="Source detail" title="Loading report…" /><LoadingBlock rows={5} /></div>;
  if (query.isError || !query.data) return <div className="page"><PageHeading eyebrow="Source detail" title="Report unavailable" /><ErrorBlock retry={() => query.refetch()} message="This report could not be loaded. It may have been removed or the service is unavailable." /></div>;
  const { report, ratingEvents, observations, runs, notes } = query.data;
  const newestRun = runs[0];
  const runWorkflow = () => runMutation.mutate({ reportId: id }, {
    onSuccess: async (run) => {
      setNotice(`Quality checks complete · ${run.decision.replaceAll('_', ' ')}`);
      await Promise.all([client.invalidateQueries({ queryKey: getGetReportQueryKey(id) }), client.invalidateQueries({ queryKey: getGetDashboardQueryKey() }), client.invalidateQueries({ queryKey: getListReportsQueryKey() })]);
      window.setTimeout(() => setNotice(''), 4200);
    },
    onError: () => setNotice('Quality check could not be completed. Try again.'),
  });
  return <div className="page">
    <div style={{ marginBottom: 20 }}><Link href="/reports" className="text-link"><ArrowDownRight size={13} style={{ transform: 'rotate(135deg)' }} /> Back to reports</Link></div>
    <PageHeading eyebrow={`${report.agencyName} · ${report.documentLabel}`} title={report.issuerName} description={`Source report · ${report.sourceFileName}`} action={<button className="button primary" onClick={runWorkflow} disabled={runMutation.isPending} data-testid="button-run-quality"><RefreshCw size={14} className={runMutation.isPending ? 'spin' : ''} /> {runMutation.isPending ? 'Running checks…' : 'Run quality checks'}</button>} />
    <div className="detail-overview"><div className="detail-icon"><FileCheck2 size={22} /></div><div><div className="row-title">{report.documentLabel}</div><div className="row-meta">{report.agencyName} · <DateLabel value={report.reportDate} /> · {report.sourceFileName}</div></div><div style={{ marginLeft: 'auto' }}><DecisionBadge decision={report.latestDecision} /></div></div>
    <div className="scope-note" style={{ marginBottom: 15 }}><strong>Analyst boundary:</strong> quality checks validate routing and data consistency only. They do not extract report content or replace human review. Source citations and period/scope remain visible below.</div>
    <div className="detail-grid">
      <div>
        <section className="panel detail-section"><div className="section-head"><h2>Rating events <span className="mono" style={{ color: 'hsl(var(--muted-foreground))', fontSize: 10, marginLeft: 5 }}>{ratingEvents.length}</span></h2><span className="small-label">human review pending</span></div>
          {ratingEvents.length ? ratingEvents.map((event) => <article className="event-card" key={event.id}>
            <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12 }}><div className="event-title">{event.subjectName}</div><DecisionBadge decision={event.reviewStatus} /></div>
            <div className="row-meta">{event.ratingKind === 'green_bond' ? 'Green-bond assessment' : 'Credit rating'} · {event.subjectType}{event.instrumentSeries ? ` · ${event.instrumentSeries}` : ''} · <span style={{ textTransform: 'capitalize' }}>{event.eventType.replaceAll('_', ' ')}</span></div>
            {event.ratingValue && <div className="event-value">{event.ratingValue}{event.outlook ? <span style={{ fontSize: 11, color: 'hsl(var(--muted-foreground))', marginLeft: 8 }}>{event.outlook} outlook</span> : null}</div>}
            {event.eventType === 'withdrawal' ? <div className="event-detail" style={{ marginTop: 8 }}>Withdrawal recorded; this is not a downgrade.{event.withdrawalReason ? ` Reason: ${event.withdrawalReason}` : ''}</div> : null}
            {event.ratingKind === 'green_bond' && event.creditRiskScope === 'non_credit' ? <div className="scope-note" style={{ marginTop: 10 }}><strong>Scope exclusion:</strong> BV2+ is a green-bond assessment, not a credit rating.</div> : null}
            {event.evidence.map((ev, index) => <Evidence key={`${event.id}-e${index}`} evidence={ev} />)}
          </article>) : <EmptyState title="No rating events" detail="No rating events are linked to this report." icon={FileCheck2} />}
        </section>
        <section className="panel detail-section"><div className="section-head"><h2>Financial observations <span className="mono" style={{ color: 'hsl(var(--muted-foreground))', fontSize: 10, marginLeft: 5 }}>{observations.length}</span></h2><span className="small-label">period and scale retained</span></div>
          {observations.length ? observations.map((observation) => <article className="observation-card" key={observation.id}>
            <div className="observation-top"><div><div className="small-label">{observation.scope} · {observation.origin}</div><div className="event-title" style={{ marginTop: 5 }}>{observation.metricLabelOriginal}</div><div className="row-meta">{observation.value.rawText || observation.value.parsedNumber || 'Value not provided'} {observation.value.scaleLabelOriginal && `· ${observation.value.scaleLabelOriginal}`}</div></div><div className="obs-value">{observation.value.normalizedValue || observation.value.parsedNumber || '—'}<div className="obs-unit">{observation.value.unitCode || observation.value.unitLabelOriginal || ''} · normalized</div></div></div>
            <div className="row-meta" style={{ marginTop: 10 }}>Match: {observation.matchStatus} · {observation.value.currencyBasis || 'Currency basis not stated'} · fiscal year end {observation.period.fiscalYearEndMonth ? `month ${observation.period.fiscalYearEndMonth}` : 'not stated'}</div>
            <span className="period-chip">{observation.period.labelOriginal || observation.period.fiscalYearLabel || observation.period.periodType.replaceAll('_', ' ')}{observation.period.durationMonths ? ` · ${observation.period.durationMonths} months` : ''}{observation.period.endDate ? ` · ended ${observation.period.endDate}` : ''}</span>
            <div style={{ marginTop: 8 }}><DecisionBadge decision={observation.reviewStatus} /></div>
            {observation.evidence.map((ev, index) => <Evidence key={`${observation.id}-e${index}`} evidence={ev} />)}
          </article>) : <EmptyState title="No observations" detail="No financial observations are linked to this report." />}</section>
      </div>
      <aside className="detail-side">
        <section className="panel side-panel"><h3>Workflow trace</h3>{newestRun ? <><div className="row-meta"><span className="status info">{newestRun.decision}</span><span><DateLabel value={newestRun.createdAt} /></span></div><div className="run-reason">{newestRun.reason}</div><div style={{ marginTop: 12 }}>{newestRun.stages.map((stage) => <div className="stage-row" key={stage.key}><span className={`stage-status-dot ${stage.status === 'needs_review' ? 'review' : ''}`} /><div><div className="stage-label">{stage.label} <span className="mono" style={{ color: 'hsl(var(--muted-foreground))', fontSize: 9 }}>· {stage.status.replaceAll('_', ' ')}</span></div><div className="stage-detail">{stage.detail}</div></div></div>)}</div></> : <EmptyState title="No quality run yet" detail="Run deterministic checks to record stage results and routing." icon={GitBranch} />}</section>
        {notes.map((note, index) => <div className="note-card" key={index}><span className="small-label">Source note</span><div style={{ marginTop: 5 }}>{note}</div></div>)}
        <div className="scope-note" style={{ marginTop: 13 }}><strong>Source metadata</strong><br />Annotation: {report.reportAnnotationState.replaceAll('_', ' ')}<br />Pending review: {report.pendingReviewCount} item(s)<br />Ratings: {report.ratingEventCount} · observations: {report.observationCount}<br /><a href={report.sourceUrl} target="_blank" rel="noreferrer" style={{ color: 'hsl(var(--primary))', display: 'inline-block', marginTop: 7 }}>Open source reference ↗</a></div>
      </aside>
    </div>
    {notice && <div className="toast" role="status">{notice}</div>}
  </div>;
}

function Evidence({ evidence }: { evidence: { claim: string; page: number; quote: string; tableName: string | null; rowLabel: string | null; columnLabel: string | null } }) {
  return <div className="evidence-box"><span className="evidence-caption">Source evidence · p. {evidence.page}{evidence.tableName ? ` · ${evidence.tableName}` : ''}</span><strong style={{ color: 'hsl(var(--foreground))' }}>{evidence.claim}</strong><br />“{evidence.quote}”{evidence.rowLabel || evidence.columnLabel ? <div style={{ marginTop: 5, fontSize: 10 }}>Row: {evidence.rowLabel || '—'} · Column: {evidence.columnLabel || '—'}</div> : null}</div>;
}

function Review() {
  const query = useListReviewQueue();
  const client = useQueryClient();
  const mutation = useReviewQueueItem();
  const [toast, setToast] = useState('');
  const decide = (item: ReviewQueueItem, decision: 'approved' | 'rejected') => mutation.mutate({ itemId: item.id, data: { decision } }, {
    onSuccess: async () => {
      setToast(`Item ${decision}. Review record updated.`);
      await Promise.all([client.invalidateQueries({ queryKey: getListReviewQueueQueryKey() }), client.invalidateQueries({ queryKey: getGetDashboardQueryKey() }), client.invalidateQueries({ queryKey: getListReportsQueryKey() }), client.invalidateQueries({ queryKey: getGetReportQueryKey(item.reportId) }), client.invalidateQueries({ queryKey: getListAlertsQueryKey() })]);
      window.setTimeout(() => setToast(''), 3800);
    },
    onError: () => setToast('Decision could not be saved. Please retry.'),
  });
  return <div className="page">
    <PageHeading eyebrow="Human decision point" title="Review queue" description="Approve or reject an individual evidence-linked item. Decisions are attributable and scoped to that item." action={<span className="status pending"><Clock3 size={11} /> Human review required</span>} />
    {query.isLoading ? <LoadingBlock rows={5} /> : query.isError ? <ErrorBlock retry={() => query.refetch()} /> : (
      <div className="review-layout">
        <section className="panel">
          <div className="panel-head"><div><h2 className="panel-title">Pending items</h2><div className="panel-kicker">{query.data?.length ?? 0} items in the decision queue</div></div><span className="status pending">PENDING</span></div>
          {query.data?.length ? query.data.map((item) => <ReviewCard key={item.id} item={item} busy={mutation.isPending} onDecide={decide} />) : <EmptyState title="Queue is clear" detail="There are no pending review items at this time." icon={CheckCheck} />}
        </section>
        <aside>
          <section className="panel side-panel"><h3>What a decision does</h3><div className="scope-note"><strong>Approve</strong> marks this item reviewed and keeps the evidence relationship intact.</div><div className="scope-note" style={{ marginTop: 9 }}><strong>Reject</strong> records that this extracted item should not be accepted as presented.</div><p className="activity-detail" style={{ marginTop: 12 }}>Decisions do not change report source material. Use report detail to inspect the wider context before acting.</p></section>
          <div className="scope-note" style={{ marginTop: 13 }}><strong>Seed provenance.</strong> All six pilot reports and their items are manually seeded. No model has extracted these examples.</div>
        </aside>
      </div>
    )}
    {toast && <div className="toast" role="status">{toast}</div>}
  </div>;
}

function ReviewCard({ item, busy, onDecide }: { item: ReviewQueueItem; busy: boolean; onDecide: (item: ReviewQueueItem, decision: 'approved' | 'rejected') => void }) {
  return <article className="review-card">
    <div className="review-top"><div><div className="review-issuer">{item.issuerName}</div><div className="review-title">{item.title}</div></div><DecisionBadge decision={item.reviewStatus} /></div>
    <div className="review-summary">{item.summary}</div>
    <div className="review-meta"><span>{item.agencyName}</span><span>·</span><DateLabel value={item.reportDate} /><span>·</span><span>{item.itemType.replaceAll('_', ' ')}</span>{item.valueLabel && <><span>·</span><strong style={{ color: 'hsl(var(--foreground))' }}>{item.valueLabel}</strong></>}{item.periodLabel && <span className="period-chip" style={{ margin: 0 }}>{item.periodLabel}</span>}</div>
    {item.evidence[0] && <Evidence evidence={item.evidence[0]} />}
    <div className="review-actions"><Link href={`/reports/${item.reportId}`} className="button subtle" data-testid={`button-context-${item.id}`}><FileSearch size={13} /> Open report context</Link><span style={{ flex: 1 }} /><button className="button" onClick={() => onDecide(item, 'rejected')} disabled={busy} data-testid={`button-reject-${item.id}`}><X size={13} /> Reject</button><button className="button primary" onClick={() => onDecide(item, 'approved')} disabled={busy} data-testid={`button-approve-${item.id}`}><Check size={13} /> Approve</button></div>
  </article>;
}

function Alerts() {
  const query = useListAlerts();
  const [filter, setFilter] = useState('all');
  const filters = ['all', 'high', 'warning', 'info'];
  const items = query.data?.filter((item) => filter === 'all' || item.severity === filter) || [];
  return <div className="page">
    <PageHeading eyebrow="Evidence feed" title="Alerts" description="Review evidence-backed signals without collapsing event type, rating scope, or period." />
    <div className="table-tools"><div className="filter-pills" aria-label="Filter alerts">{filters.map((item) => <button className={`filter-pill ${filter === item ? 'selected' : ''}`} onClick={() => setFilter(item)} key={item} data-testid={`button-filter-${item}`}>{item === 'all' ? 'All alerts' : item}</button>)}</div><span className="list-summary">{query.isLoading ? '…' : items.length} ALERTS</span></div>
    {query.isLoading ? <LoadingBlock rows={5} /> : query.isError ? <ErrorBlock retry={() => query.refetch()} /> : <section className="panel">{items.length ? items.map((alert) => <AlertCard alert={alert} key={alert.id} />) : <EmptyState title={filter === 'all' ? 'No alerts to show' : `No ${filter} alerts`} detail="Alerts appear when the service identifies an evidence-backed item worth review." icon={ShieldCheck} />}</section>}
    <div className="scope-note" style={{ marginTop: 14 }}>A withdrawal is represented as a withdrawal event, not a downgrade. Green-bond assessments such as Termoeléctrica BV2+ are explicitly outside credit-rating scope.</div>
  </div>;
}

function AlertCard({ alert }: { alert: Alert }) {
  const evidence = alert.evidence[0];
  return <article className="alert-card">
    <div><span className="alert-date"><DateLabel value={alert.reportDate} /></span><div style={{ marginTop: 7 }}><span className={`status ${alert.severity}`}>{alert.severity}</span></div></div>
    <div><div className="small-label">{alert.issuerName} · {alert.alertType.replaceAll('_', ' ')}</div><h2 className="alert-card-title">{alert.title}</h2><div className="alert-card-desc">{alert.description}</div>{evidence && <div className="alert-evidence">“{evidence.quote}” · page {evidence.page}{evidence.tableName ? ` · ${evidence.tableName}` : ''}</div>}</div>
    <Link href={`/reports/${alert.reportId}`} className="text-link" data-testid={`link-alert-report-${alert.id}`}>Source report <ArrowRight size={12} /></Link>
  </article>;
}

function Router() {
  const [location] = useLocation();
  return <ErrorBoundary resetKey={location}><Shell><Switch>
    <Route path="/" component={Dashboard} />
    <Route path="/reports" component={Reports} />
    <Route path="/reports/:reportId" component={ReportDetailPage} />
    <Route path="/review" component={Review} />
    <Route path="/alerts" component={Alerts} />
    <Route component={NotFound} />
  </Switch></Shell></ErrorBoundary>;
}

function App() {
  return <QueryClientProvider client={queryClient}><TooltipProvider><WouterRouter base={import.meta.env.BASE_URL.replace(/\/$/, '')}><Router /></WouterRouter><Toaster /></TooltipProvider></QueryClientProvider>;
}

export default App;
