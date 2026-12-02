/**
 * 컬렉션 하나의 기기 내보내기 매핑 편집기.
 * 저장은 "말로 바꾸기"와 같은 흐름: 수정안 → diff 미리보기 → 확인 → 새 버전(롤백 가능).
 * 수정안은 편집기(LLM)가 만들기 때문에, 요청한 매핑과 정확히 같은지 확인한 뒤에만 적용할 수 있다.
 */
import { useState } from 'react';
import { Alert, Platform, Text, View } from 'react-native';

import { DiffCards } from '@/components/DiffCards';
import { Banner, Button, Chip, Empty, Segmented } from '@/components/ui';
import type { CollectionSpec } from '@/features/collections/types';
import { errorMessage } from '@/features/api';
import { useConfirmEdit, useProposeEdit } from '@/features/queries';
import type { AgentConfig, EditProposal } from '@/features/types';
import { confirmErrorMessage } from '@/lib/editErrors';

import { requestDevicePermission } from '../device';
import {
  eligibleFields,
  mappingEditMessage,
  OPTIONAL_ROLES,
  proposalMatchesMapping,
  roleLabel,
  rolesForTarget,
  suggestMapping,
  supportedTargets,
  TARGET_LABEL,
  validateMapping,
  type DevicePlatform,
} from '../mapping';
import { syncDeviceExports } from '../sync';
import type { DeviceExportMapping, DeviceTarget, MappingRole } from '../types';

export function MappingEditor({
  agentId,
  config,
  spec,
  initial,
  onClose,
}: {
  agentId: number;
  config: AgentConfig;
  spec: CollectionSpec;
  initial: DeviceExportMapping | null;
  onClose: () => void;
}) {
  const platform = Platform.OS as DevicePlatform;
  const targets = supportedTargets(platform);
  const [draft, setDraft] = useState<DeviceExportMapping | null>(
    () => initial ?? suggestMapping(spec, spec.key, platform),
  );
  const [proposal, setProposal] = useState<EditProposal | null>(null);
  const [requested, setRequested] = useState<DeviceExportMapping | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const propose = useProposeEdit(agentId);
  const confirm = useConfirmEdit(agentId);

  if (!draft) {
    return (
      <Empty
        title="내보낼 수 없는 컬렉션이에요"
        description="날짜나 날짜·시간 필드가 있어야 캘린더·미리알림으로 내보낼 수 있어요."
      />
    );
  }

  const errors = validateMapping(draft, spec, platform);
  const setRole = (role: MappingRole, key: string | null) => setDraft({ ...draft, [role]: key });
  const setTarget = (target: DeviceTarget) => setDraft({ ...draft, target });

  const send = (mapping: DeviceExportMapping | null) => {
    setNotice(null);
    setRequested(mapping);
    propose.mutate(mappingEditMessage(spec.name, spec.key, mapping), {
      onSuccess: setProposal,
      onError: (e) => setNotice(errorMessage(e)),
    });
  };

  const matches =
    proposal !== null && proposalMatchesMapping(config, proposal.new_config, spec.key, requested);

  const apply = () => {
    if (!proposal?.proposal_id) {
      return;
    }
    confirm.mutate(proposal.proposal_id, {
      onSuccess: async (version) => {
        if (requested) {
          await requestDevicePermission(requested.target).catch(() => undefined);
        }
        void syncDeviceExports().catch(() => undefined);
        Alert.alert('적용했어요', `버전 ${version.version}으로 저장했어요.`);
        onClose();
      },
      onError: (e) => {
        const { title, message } = confirmErrorMessage(e);
        setProposal(null);
        setNotice(`${title}. ${message}`);
      },
    });
  };

  if (proposal) {
    const hasChanges = proposal.diff_summary.length > 0;
    return (
      <View className="gap-3" testID="mapping-proposal">
        <Text className="text-base font-bold text-gray-900">
          {hasChanges ? '이렇게 바뀌어요' : '바뀌는 설정이 없어요'}
        </Text>
        {hasChanges ? <DiffCards lines={proposal.diff_summary} /> : null}
        {hasChanges && !matches ? (
          <Banner
            testID="mapping-mismatch"
            tone="red"
            title="요청과 다른 수정안이 만들어졌어요"
            description="적용하지 않았어요. 다시 만들어 주세요."
          />
        ) : null}
        <View className="flex-row gap-2">
          <Button
            label="다시 고르기"
            variant="secondary"
            className="flex-1"
            onPress={() => setProposal(null)}
          />
          <Button
            testID="mapping-apply"
            label="적용"
            className="flex-[2]"
            disabled={!proposal.proposal_id || !matches}
            loading={confirm.isPending}
            onPress={apply}
          />
        </View>
      </View>
    );
  }

  return (
    <View className="gap-3" testID="mapping-editor">
      {notice ? <Banner tone="red" title={notice} /> : null}
      {targets.length > 1 ? (
        <Segmented<DeviceTarget>
          value={draft.target}
          onChange={setTarget}
          options={targets.map((t) => ({ value: t, label: TARGET_LABEL[t] }))}
        />
      ) : null}
      {rolesForTarget(draft.target).map((role) => {
        const fields = eligibleFields(spec, role);
        const optional = OPTIONAL_ROLES.includes(role);
        if (fields.length === 0 && optional) {
          return null;
        }
        return (
          <View key={role} testID={`mapping-role-${role}`}>
            <Text className="mb-1.5 text-sm font-semibold text-gray-500">
              {roleLabel(role, draft.target)}
              {optional ? ' (선택)' : ''}
            </Text>
            <View className="flex-row flex-wrap gap-2">
              {optional ? (
                <Chip label="없음" selected={!draft[role]} onPress={() => setRole(role, null)} />
              ) : null}
              {fields.map((f) => (
                <Chip
                  key={f.key}
                  label={f.label}
                  selected={draft[role] === f.key}
                  onPress={() => setRole(role, f.key)}
                />
              ))}
            </View>
          </View>
        );
      })}
      {errors.length > 0 ? (
        <Banner tone="orange" title="매핑을 확인해 주세요" description={errors.join('\n')} />
      ) : null}
      <View className="flex-row flex-wrap gap-2">
        <Button label="취소" variant="secondary" small onPress={onClose} />
        {initial ? (
          <Button
            testID="mapping-disable"
            label="내보내기 끄기"
            variant="danger"
            small
            loading={propose.isPending && requested === null}
            onPress={() => send(null)}
          />
        ) : null}
        <Button
          testID="mapping-propose"
          label="수정안 만들기"
          small
          className="flex-1"
          disabled={errors.length > 0}
          loading={propose.isPending && requested !== null}
          onPress={() => send(draft)}
        />
      </View>
      <Text className="text-xs text-gray-400">
        바로 바뀌지 않아요. 변경 전/후를 먼저 보여드리고, 확인하면 새 버전으로 저장해요.
      </Text>
    </View>
  );
}
