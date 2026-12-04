import { useRef } from 'react';
import { Alert, Modal, Pressable, ScrollView, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { Button } from '@/components/ui';
import IconBasket from '@tabler/icons-react-native/IconBasket';
import IconBell from '@tabler/icons-react-native/IconBell';
import IconCalendar from '@tabler/icons-react-native/IconCalendar';
import IconCalendarMonth from '@tabler/icons-react-native/IconCalendarMonth';
import IconCalendarWeek from '@tabler/icons-react-native/IconCalendarWeek';
import IconCheck from '@tabler/icons-react-native/IconCheck';
import IconChecklist from '@tabler/icons-react-native/IconChecklist';
import IconCut from '@tabler/icons-react-native/IconCut';
import IconDatabase from '@tabler/icons-react-native/IconDatabase';
import IconDeviceMobile from '@tabler/icons-react-native/IconDeviceMobile';
import IconExternalLink from '@tabler/icons-react-native/IconExternalLink';
import IconFileSpreadsheet from '@tabler/icons-react-native/IconFileSpreadsheet';
import IconFilter from '@tabler/icons-react-native/IconFilter';
import IconList from '@tabler/icons-react-native/IconList';
import IconListDetails from '@tabler/icons-react-native/IconListDetails';
import IconMessage from '@tabler/icons-react-native/IconMessage';
import IconMessageCircle from '@tabler/icons-react-native/IconMessageCircle';
import IconMicrophone from '@tabler/icons-react-native/IconMicrophone';
import IconNotes from '@tabler/icons-react-native/IconNotes';
import IconPencil from '@tabler/icons-react-native/IconPencil';
import IconPlus from '@tabler/icons-react-native/IconPlus';
import IconReceipt from '@tabler/icons-react-native/IconReceipt';
import IconRepeat from '@tabler/icons-react-native/IconRepeat';
import IconReport from '@tabler/icons-react-native/IconReport';
import IconSearch from '@tabler/icons-react-native/IconSearch';
import IconTags from '@tabler/icons-react-native/IconTags';
import IconWallet from '@tabler/icons-react-native/IconWallet';
const symbols = {
  add: IconPlus,
  talk: IconMessageCircle,
  record: IconDatabase,
  field: IconListDetails,
  check: IconCheck,
  'device-mobile': IconDeviceMobile,
  'calendar-week': IconCalendarWeek,
  'calendar-month': IconCalendarMonth,
  checklist: IconChecklist,
  cut: IconCut,
  'file-spreadsheet': IconFileSpreadsheet,
  'external-link': IconExternalLink,
  search: IconSearch,
  list: IconList,
  'list-details': IconListDetails,
  basket: IconBasket,
  bell: IconBell,
  calendar: IconCalendar,
  filter: IconFilter,
  database: IconDatabase,
  receipt: IconReceipt,
  microphone: IconMicrophone,
  message: IconMessage,
  report: IconReport,
  repeat: IconRepeat,
  wallet: IconWallet,
  notes: IconNotes,
  tags: IconTags,
  pencil: IconPencil,
} as const;
export type GlyphName = keyof typeof symbols;
export function Glyph({ name, color = '#2563eb' }: { name: GlyphName; color?: string }) {
  const Icon = symbols[name];
  return <Icon size={22} color={color} stroke={2} />;
}
const tones: Record<string, string> = {
  기록: '#087f69',
  언제: '#996400',
  조건: '#7541aa',
  동작: '#216bb0',
  출력: '#ad456a',
};
export function CategoryIcon({ category, iconKey }: { category?: string; iconKey?: string }) {
  return (
    <Glyph
      name={
        iconKey && Object.hasOwn(symbols, iconKey) ? (iconKey as keyof typeof symbols) : 'basket'
      }
      color={tones[category ?? ''] ?? '#216bb0'}
    />
  );
}
/** 도시락 아이콘으로 고를 수 있는 앱 아이콘 */
export const boxIcons: GlyphName[] = [
  'basket',
  'wallet',
  'calendar',
  'checklist',
  'notes',
  'bell',
  'receipt',
  'report',
  'repeat',
  'tags',
];
export function IconPicker({
  value,
  onChange,
}: {
  value: string;
  onChange: (icon: GlyphName) => void;
}) {
  return (
    <View className="flex-row flex-wrap gap-2">
      {boxIcons.map((name) => {
        const selected = name === value;
        return (
          <Pressable
            key={name}
            testID={'icon-' + name}
            accessibilityRole="button"
            accessibilityLabel={'아이콘 ' + (boxIcons.indexOf(name) + 1)}
            accessibilityState={{ selected }}
            onPress={() => onChange(name)}
            className={`h-12 w-12 items-center justify-center rounded-full ${selected ? 'bg-blue-600' : 'bg-blue-50'}`}
          >
            <Glyph name={name} color={selected ? 'white' : '#2563eb'} />
          </Pressable>
        );
      })}
    </View>
  );
}
export function TalkButton({ onPress }: { onPress: () => void }) {
  return (
    <Pressable
      testID="open-edit"
      accessibilityRole="button"
      onPress={onPress}
      className="flex-row items-center justify-center gap-2 rounded-2xl bg-blue-600 p-4"
    >
      <Glyph name="talk" color="white" />
      <Text className="text-lg font-bold text-white">말로 바꾸기</Text>
    </Pressable>
  );
}
export function Chip({
  label,
  selected = false,
  check = false,
  onPress,
  icon,
  accessibilityLabel,
}: {
  label: string;
  accessibilityLabel?: string;
  selected?: boolean;
  check?: boolean;
  onPress: () => void;
  icon?: 'record' | 'field';
}) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel}
      accessibilityState={{ selected }}
      onPress={onPress}
      className={`flex-row items-center gap-2 rounded-2xl px-4 py-3 ${selected ? 'bg-blue-600' : 'bg-blue-50'}`}
    >
      {check && selected && <Glyph name="check" color="white" />}
      {icon && <Glyph name={icon} color={selected ? 'white' : '#2563eb'} />}
      <Text
        className={
          selected ? 'text-base font-bold text-white' : 'text-base font-semibold text-blue-800'
        }
      >
        {label}
      </Text>
    </Pressable>
  );
}
export function confirmClose(dirty: boolean, close: () => void) {
  if (!dirty) return close();
  Alert.alert('저장하지 않은 변경이 있어요', '변경을 버리고 닫을까요?', [
    { text: '계속 고치기', style: 'cancel' },
    { text: '변경 버리기', style: 'destructive', onPress: close },
  ]);
}
export function Sheet({
  title,
  children,
  dirty,
  onClose,
  onSave,
}: {
  title: string;
  children: React.ReactNode;
  dirty: boolean;
  onClose: () => void;
  onSave: () => void;
}) {
  const close = () => confirmClose(dirty, onClose);
  return (
    <Modal transparent animationType="slide" onRequestClose={close}>
      <View className="flex-1 justify-end bg-black/40">
        <SafeAreaView
          edges={['bottom']}
          style={{
            maxHeight: '90%',
            backgroundColor: 'white',
            borderTopLeftRadius: 24,
            borderTopRightRadius: 24,
          }}
        >
          <View className="flex-row items-center justify-between px-5 pt-4">
            <Text className="flex-1 text-xl font-bold">{title}</Text>
            <Button small variant="ghost" label="닫기" onPress={close} />
          </View>
          <ScrollView keyboardShouldPersistTaps="handled" contentContainerClassName="gap-4 p-5">
            {children}
          </ScrollView>
          <View className="border-t border-gray-100 p-4">
            <Button label="저장" disabled={!dirty} onPress={onSave} />
          </View>
        </SafeAreaView>
      </View>
    </Modal>
  );
}
function Wheel({
  count,
  value,
  unit,
  onChange,
}: {
  count: number;
  value: number;
  unit: string;
  onChange: (n: number) => void;
}) {
  const ref = useRef<React.ComponentRef<typeof ScrollView>>(null);
  return (
    <ScrollView
      ref={ref}
      style={{ height: 132, flex: 1 }}
      nestedScrollEnabled
      snapToInterval={44}
      decelerationRate="fast"
      showsVerticalScrollIndicator={false}
      contentContainerStyle={{ paddingVertical: 44 }}
      onContentSizeChange={() => ref.current?.scrollTo({ y: value * 44, animated: false })}
      onMomentumScrollEnd={(e) =>
        onChange(Math.min(count - 1, Math.max(0, Math.round(e.nativeEvent.contentOffset.y / 44))))
      }
    >
      {Array.from({ length: count }, (_, i) => (
        <Pressable
          key={i}
          accessibilityRole="button"
          accessibilityState={{ selected: i === value }}
          onPress={() => {
            onChange(i);
            ref.current?.scrollTo({ y: i * 44 });
          }}
          style={{ height: 44, alignItems: 'center', justifyContent: 'center' }}
        >
          <Text
            className={value === i ? 'text-xl font-bold text-blue-700' : 'text-base text-gray-500'}
          >
            {i}
            {unit}
          </Text>
        </Pressable>
      ))}
    </ScrollView>
  );
}
export function TimeWheel({ value, onChange }: { value: string; onChange: (s: string) => void }) {
  const [h, m] = (/^\d\d:\d\d$/.test(value) ? value : '09:00').split(':').map(Number);
  const set = (a: number, b: number) =>
    onChange([a, b].map((n) => String(n).padStart(2, '0')).join(':'));
  return (
    <View className="flex-row rounded-2xl bg-gray-50">
      <Wheel count={24} value={h!} unit="시" onChange={(n) => set(n, m!)} />
      <Wheel count={60} value={m!} unit="분" onChange={(n) => set(h!, n)} />
    </View>
  );
}
