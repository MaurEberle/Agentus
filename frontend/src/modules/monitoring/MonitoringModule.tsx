import { useEffect } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { useMediaQuery } from '@/hooks/useMediaQuery';
import { cn } from '@/lib/utils';
import { hintMonitoringTab } from '@/lib/waitAsk';
import { useAppStore } from '@/store';
import type { ServiceStatus } from '@/store/session';
import { setDevScenario, useLiveMonitoring } from '@/modules/monitoring/live/adapter';
import { hasChatInput } from '@/modules/monitoring/model/graph';
import { formatRunLogMessage } from '@/modules/monitoring/model/logMessage';
import { MOCK_SCENARIOS } from '@/modules/monitoring/model/types';
import { ActivityPanel } from '@/modules/monitoring/activity/ActivityPanel';
import { NetworkChat } from '@/modules/monitoring/chat/NetworkChat';
import { MiniGraph } from '@/modules/monitoring/graph/MiniGraph';
import { LogPanel } from '@/modules/monitoring/log/LogPanel';
import { ResourcesPanel } from '@/modules/monitoring/resources/ResourcesPanel';
import { RunHeader } from '@/modules/monitoring/run-header/RunHeader';
import { useMonitoringStore } from '@/modules/monitoring/store';
import { HeightGrip, SplitRow, WidthGrip, paneColStyle, useMonitoringPanes } from '@/modules/monitoring/PaneGrips';
import { moduleCardClass } from '@/modules/moduleCard';
import { chatAttentionClass, useChatWaiting } from '@/modules/monitoring/chat/chatWaiting';

export function MonitoringModule() {
  const { t } = useTranslation();
  const [params] = useSearchParams();
  useLiveMonitoring(params.get('mock'));

  const serviceStatus = useAppStore((state) => state.serviceStatus);
  const waitAsk = useAppStore((state) => state.waitAsk);
  const activeNetworkName = useAppStore((state) => state.activeNetworkName);
  const activeNetworkId = useAppStore((state) => state.activeNetworkId);
  const run = useMonitoringStore((state) => state.run);
  const resources = useMonitoringStore((state) => state.resources);
  const tab = useMonitoringStore((state) => state.tab);
  const setTab = useMonitoringStore((state) => state.setTab);
  const adapterErrorKey = useMonitoringStore((state) => state.adapterErrorKey);
  const lastErrorMessage = useMonitoringStore((state) => state.lastErrorMessage);
  const setSelectedNodeId = useMonitoringStore((state) => state.setSelectedNodeId);
  const setSelectedLogId = useMonitoringStore((state) => state.setSelectedLogId);
  const clearLogFilter = useMonitoringStore((state) => state.clearLogFilter);
  const [panes, setPanes] = useMonitoringPanes();
  const wide = useMediaQuery('(min-width: 768px)');

  const chat = hasChatInput(run?.graph);
  const waiting = useChatWaiting(run, serviceStatus);
  const empty = !run;
  const dimmed = serviceStatus === 'disconnected' || serviceStatus === 'stopping';
  const indexingName = indexingNodeName(run);

  useEffect(() => {
    if (!chat && tab === 'chat') setTab('log');
  }, [chat, setTab, tab]);

  useEffect(() => {
    hintMonitoringTab(tab);
  }, [tab]);

  // At the start of a run the chat is where the user has to act: show it.
  useEffect(() => {
    if (waiting === 'input' && chat) setTab('chat');
  }, [waiting, chat, setTab]);

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.key !== 'Escape') return;
      setSelectedNodeId(null);
      setSelectedLogId(null);
      clearLogFilter();
    }
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [clearLogFilter, setSelectedLogId, setSelectedNodeId]);

  return (
    <div className="flex min-h-full w-full min-w-0 flex-col gap-4 p-4 pb-24 [overflow-anchor:none] md:p-6 md:pb-24">
      {import.meta.env.DEV ? <DevBar /> : null}
      <StatusBanner
        status={serviceStatus}
        errorMessage={lastErrorMessage}
        adapterErrorKey={adapterErrorKey}
        indexingName={indexingName}
      />
      {run?.archived ? (
        <Alert>
          <AlertTitle>{t('monitoring.header.lastRun')}</AlertTitle>
          <AlertDescription>{t('monitoring.empty.lastRunBody')}</AlertDescription>
        </Alert>
      ) : null}
      {empty ? (
        <Card className={moduleCardClass}>
          <CardContent className="space-y-2 overflow-y-auto p-6">
            <p className="font-medium">{t('monitoring.empty.stoppedTitle')}</p>
            <p className="text-sm text-muted-foreground">{t('monitoring.empty.stoppedBody')}</p>
            {activeNetworkId ? (
              <p className="text-sm">
                {t('monitoring.empty.stoppedActive', { name: activeNetworkName ?? activeNetworkId })}
              </p>
            ) : (
              <p className="text-sm text-muted-foreground">{t('monitoring.empty.stoppedNoNetwork')}</p>
            )}
          </CardContent>
        </Card>
      ) : run ? (
        <>
          <RunHeader run={run} serviceStatus={serviceStatus} />
          {resources || !run.archived ? <ResourcesPanel resources={resources} dimmed={dimmed} /> : null}
          <div className="flex w-full min-w-0 flex-col">
            <Card className={cn(moduleCardClass, chatAttentionClass(waiting))} style={{ height: panes.chatH }}>
              <div className="flex gap-1 border-b px-2 pt-2" role="tablist" aria-label={t('monitoring.tabs.chat')}>
                {chat ? (
                  <TabButton
                    active={tab === 'chat'}
                    waiting={Boolean(waitAsk) || waiting !== null}
                    waitingLabel={t('shell.waitAsk')}
                    onClick={() => setTab('chat')}
                  >
                    {t('monitoring.tabs.chat')}
                  </TabButton>
                ) : null}
                <TabButton active={tab === 'log' || !chat} onClick={() => setTab('log')}>
                  {t('monitoring.tabs.log')}
                </TabButton>
              </div>
              <CardContent className="flex min-h-0 flex-1 flex-col pt-4">
                {chat && tab === 'chat' ? (
                  <NetworkChat run={run} serviceStatus={serviceStatus} />
                ) : (
                  <LogPanel run={run} />
                )}
              </CardContent>
            </Card>
            <HeightGrip
              label={t('monitoring.resize.chatHeight')}
              value={panes.chatH}
              onChange={(chatH) => setPanes({ chatH })}
            />
          </div>
          <SplitRow>
            <div
              className="flex w-full min-w-0 flex-col md:min-w-[12rem]"
              style={wide ? paneColStyle(panes.graphShare) : undefined}
            >
              <div className="min-h-0 w-full" style={{ height: panes.graphH }}>
                <MiniGraph run={run} dimmed={dimmed} />
              </div>
              <HeightGrip
                label={t('monitoring.resize.graphHeight')}
                value={panes.graphH}
                onChange={(graphH) => setPanes({ graphH })}
              />
            </div>
            <WidthGrip
              label={t('monitoring.resize.splitWidth')}
              share={panes.graphShare}
              onChange={(graphShare) => setPanes({ graphShare })}
            />
            <div
              className="flex w-full min-w-0 flex-col md:min-w-[12rem]"
              style={wide ? paneColStyle(1 - panes.graphShare) : undefined}
            >
              <div className="min-h-0 w-full" style={{ height: panes.activityH }}>
                <ActivityPanel run={run} dimmed={dimmed} />
              </div>
              <HeightGrip
                label={t('monitoring.resize.activityHeight')}
                value={panes.activityH}
                onChange={(activityH) => setPanes({ activityH })}
              />
            </div>
          </SplitRow>
        </>
      ) : (
        <Card className={moduleCardClass}>
          <CardContent className="overflow-y-auto p-6 text-sm text-muted-foreground">{t('monitoring.empty.stoppedBody')}</CardContent>
        </Card>
      )}
    </div>
  );
}

function TabButton({
  active,
  onClick,
  children,
  waiting,
  waitingLabel,
}: {
  active: boolean;
  onClick: () => void;
  children: string;
  waiting?: boolean;
  waitingLabel?: string;
}) {
  return (
    <button
      type="button"
      role="tab"
      aria-selected={active}
      aria-label={waiting && waitingLabel ? `${children}. ${waitingLabel}` : undefined}
      className={cn(
        '-mb-px border-b-2 px-3 py-2 text-sm transition-colors',
        active
          ? 'border-primary font-semibold text-foreground'
          : 'border-transparent font-medium text-muted-foreground hover:text-foreground',
      )}
      onClick={onClick}
    >
      <span className="inline-flex items-center gap-1.5">
        {children}
        {waiting ? <span className="size-2 rounded-full bg-warning" aria-hidden /> : null}
      </span>
    </button>
  );
}

function indexingNodeName(run: { graph: { nodes: Array<{ id: string; type: string; data: { displayName?: string } }> }; nodesRuntime: Record<string, { waitReason?: string }> } | null) {
  if (!run) return null;
  const id = Object.entries(run.nodesRuntime).find(([, node]) => node.waitReason === 'index')?.[0];
  if (!id) return null;
  const node = run.graph.nodes.find((item) => item.id === id);
  if (!node) return id;
  const name = node.data.displayName?.trim();
  return name || node.type;
}

function StatusBanner({
  status,
  errorMessage,
  adapterErrorKey,
  indexingName,
}: {
  status: ServiceStatus;
  errorMessage: string | null;
  adapterErrorKey: string | null;
  indexingName: string | null;
}) {
  const { t } = useTranslation();
  if (status === 'stopped' || status === 'running') {
    if (adapterErrorKey && status === 'running') {
      return (
        <Alert>
          <AlertTitle>{t(adapterErrorKey)}</AlertTitle>
        </Alert>
      );
    }
    return null;
  }
  if (status === 'disconnected') {
    return (
      <Alert>
        <AlertTitle>{t('monitoring.empty.disconnectedTitle')}</AlertTitle>
        <AlertDescription>{t('monitoring.empty.disconnectedBody')}</AlertDescription>
      </Alert>
    );
  }
  if (status === 'starting') {
    return (
      <Alert>
        <AlertTitle>{t(indexingName ? 'monitoring.empty.indexingTitle' : 'monitoring.empty.startingTitle')}</AlertTitle>
        {indexingName ? <AlertDescription>{t('monitoring.empty.indexingBody', { name: indexingName })}</AlertDescription> : null}
      </Alert>
    );
  }
  if (status === 'stopping') {
    return (
      <Alert>
        <AlertTitle>{t('monitoring.empty.stoppingTitle')}</AlertTitle>
      </Alert>
    );
  }
  return (
    <Alert variant="destructive">
      <AlertTitle>{t('monitoring.empty.errorTitle')}</AlertTitle>
      {errorMessage ? <AlertDescription>{formatRunLogMessage(errorMessage, t)}</AlertDescription> : null}
    </Alert>
  );
}

function DevBar() {
  const { t } = useTranslation();
  const [params, setParams] = useSearchParams();
  const current = params.get('mock');
  return (
    <div className="flex flex-wrap items-center gap-2 rounded-md border border-dashed p-2">
      <span className="text-xs text-muted-foreground">{t('monitoring.dev.label')}</span>
      {MOCK_SCENARIOS.map((id) => (
        <Button
          key={id}
          type="button"
          size="sm"
          variant={current === id ? 'default' : 'outline'}
          onClick={() => {
            setDevScenario(id);
            setParams({ mock: id }, { replace: true });
          }}
        >
          {t(`monitoring.dev.${id}`)}
        </Button>
      ))}
    </div>
  );
}
