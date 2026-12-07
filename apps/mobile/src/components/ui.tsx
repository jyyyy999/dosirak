/**
 * 토스 스타일 공용 UI. 회색 배경 위 흰 카드, 큰 숫자, 파란 주요 버튼.
 * 색은 tailwind 기본 팔레트(gray·blue·red)를 쓰고, 차트처럼 hex가 필요한 곳은 theme.ts를 쓴다.
 */
import type { ReactNode } from 'react';
import {
  ActivityIndicator,
  Pressable,
  RefreshControl,
  ScrollView,
  Text,
  TextInput,
  View,
  type TextInputProps,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { errorMessage } from '@/features/api';
import { useTabBarInset } from '@/theme';

export function Screen({
  children,
  scroll = true,
  refreshing,
  onRefresh,
  edges = ['top'],
  footer,
}: {
  children: ReactNode;
  scroll?: boolean;
  refreshing?: boolean;
  onRefresh?: () => void;
  edges?: ('top' | 'bottom')[];
  footer?: ReactNode;
}) {
  // 탭 안 화면이면 떠 있는 탭 바에 가리지 않게 그만큼 아래 여백을 더 둔다(탭 밖은 0).
  const tabInset = useTabBarInset();
  return (
    <SafeAreaView className="flex-1 bg-gray-100" edges={edges}>
      {scroll ? (
        <ScrollView
          contentContainerClassName="gap-3 px-4 pb-10 pt-2"
          contentContainerStyle={tabInset ? { paddingBottom: tabInset + 40 } : undefined}
          keyboardShouldPersistTaps="handled"
          refreshControl={
            onRefresh ? (
              <RefreshControl refreshing={refreshing ?? false} onRefresh={onRefresh} />
            ) : undefined
          }
        >
          {children}
        </ScrollView>
      ) : (
        <View className="flex-1">{children}</View>
      )}
      {footer}
    </SafeAreaView>
  );
}

export function Header({ title, right }: { title: string; right?: ReactNode }) {
  return (
    <View className="flex-row items-center justify-between pb-1 pt-3">
      <Text className="text-2xl font-bold text-gray-900">{title}</Text>
      {right}
    </View>
  );
}

export function Card({
  children,
  onPress,
  className = '',
  testID,
}: {
  children: ReactNode;
  onPress?: () => void;
  className?: string;
  testID?: string;
}) {
  const base = `rounded-3xl bg-white p-5 ${className}`;
  if (onPress) {
    return (
      <Pressable testID={testID} onPress={onPress} className={`${base} active:opacity-70`}>
        {children}
      </Pressable>
    );
  }
  return (
    <View testID={testID} className={base}>
      {children}
    </View>
  );
}

export function CardTitle({ title, action }: { title: string; action?: ReactNode }) {
  return (
    <View className="mb-3 flex-row items-center justify-between">
      <Text className="text-base font-bold text-gray-900">{title}</Text>
      {action}
    </View>
  );
}

export function LinkText({ label, onPress }: { label: string; onPress: () => void }) {
  return (
    <Pressable onPress={onPress} hitSlop={8}>
      <Text className="text-sm font-medium text-gray-500">{label} ›</Text>
    </Pressable>
  );
}

export function BigAmount({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <View>
      <Text className="text-sm font-medium text-gray-500">{label}</Text>
      <Text className="mt-1 text-3xl font-bold text-gray-900">{value}</Text>
      {sub ? <Text className="mt-1 text-sm text-gray-500">{sub}</Text> : null}
    </View>
  );
}

type ButtonVariant = 'primary' | 'secondary' | 'danger' | 'ghost';

const BUTTON_STYLES: Record<ButtonVariant, { box: string; text: string }> = {
  primary: { box: 'bg-blue-500', text: 'text-white' },
  secondary: { box: 'bg-gray-100', text: 'text-gray-700' },
  danger: { box: 'bg-red-50', text: 'text-red-500' },
  ghost: { box: 'bg-transparent', text: 'text-blue-500' },
};

export function Button({
  label,
  onPress,
  variant = 'primary',
  disabled,
  loading,
  small,
  className = '',
  testID,
}: {
  label: string;
  onPress: () => void;
  variant?: ButtonVariant;
  disabled?: boolean;
  loading?: boolean;
  small?: boolean;
  className?: string;
  testID?: string;
}) {
  const style = BUTTON_STYLES[variant];
  const inactive = disabled || loading;
  return (
    <Pressable
      testID={testID}
      accessibilityRole="button"
      accessibilityState={{ disabled: inactive }}
      disabled={inactive}
      onPress={onPress}
      className={`items-center justify-center rounded-2xl ${small ? 'px-3 py-2' : 'px-4 py-4'} ${style.box} ${inactive ? 'opacity-40' : 'active:opacity-80'} ${className}`}
    >
      {loading ? (
        <ActivityIndicator color={variant === 'primary' ? '#fff' : '#3182F6'} />
      ) : (
        <Text className={`${small ? 'text-sm' : 'text-base'} font-semibold ${style.text}`}>
          {label}
        </Text>
      )}
    </Pressable>
  );
}

/** 화면 아래 고정 버튼 영역 */
export function BottomBar({ children }: { children: ReactNode }) {
  return (
    <View className="flex-row gap-2 border-t border-gray-100 bg-white px-4 py-3">{children}</View>
  );
}

export function Segmented<T extends string>({
  options,
  value,
  onChange,
}: {
  options: { value: T; label: string }[];
  value: T;
  onChange: (value: T) => void;
}) {
  return (
    <View className="flex-row rounded-2xl bg-gray-200 p-1">
      {options.map((o) => {
        const active = o.value === value;
        return (
          <Pressable
            key={o.value}
            accessibilityRole="tab"
            accessibilityState={{ selected: active }}
            onPress={() => onChange(o.value)}
            className={`flex-1 items-center rounded-xl py-2 ${active ? 'bg-white' : ''}`}
          >
            <Text className={`text-sm font-semibold ${active ? 'text-gray-900' : 'text-gray-500'}`}>
              {o.label}
            </Text>
          </Pressable>
        );
      })}
    </View>
  );
}

export function Chip({
  label,
  selected,
  onPress,
}: {
  label: string;
  selected?: boolean;
  onPress?: () => void;
}) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityState={{ selected }}
      className={`rounded-full px-3 py-2 ${selected ? 'bg-blue-500' : 'bg-gray-100'}`}
    >
      <Text className={`text-sm font-medium ${selected ? 'text-white' : 'text-gray-700'}`}>
        {label}
      </Text>
    </Pressable>
  );
}

export function Badge({
  label,
  tone = 'gray',
}: {
  label: string;
  tone?: 'gray' | 'blue' | 'red' | 'green' | 'orange';
}) {
  const tones = {
    gray: 'bg-gray-100 text-gray-600',
    blue: 'bg-blue-50 text-blue-600',
    red: 'bg-red-50 text-red-500',
    green: 'bg-green-50 text-green-600',
    orange: 'bg-orange-50 text-orange-600',
  } as const;
  const [bg, fg] = tones[tone].split(' ') as [string, string];
  return (
    <View className={`self-start rounded-md px-2 py-1 ${bg}`}>
      <Text className={`text-xs font-semibold ${fg}`}>{label}</Text>
    </View>
  );
}

export function Row({
  left,
  title,
  subtitle,
  right,
  onPress,
  testID,
}: {
  left?: ReactNode;
  title: string;
  subtitle?: string | null;
  right?: ReactNode;
  onPress?: () => void;
  testID?: string;
}) {
  const content = (
    <>
      {left ? <View className="mr-3">{left}</View> : null}
      <View className="flex-1">
        <Text className="text-base font-medium text-gray-900" numberOfLines={1}>
          {title}
        </Text>
        {subtitle ? (
          <Text className="mt-0.5 text-sm text-gray-500" numberOfLines={2}>
            {subtitle}
          </Text>
        ) : null}
      </View>
      {right ? <View className="ml-3 items-end">{right}</View> : null}
    </>
  );
  if (onPress) {
    return (
      <Pressable
        testID={testID}
        onPress={onPress}
        className="flex-row items-center py-3 active:opacity-60"
      >
        {content}
      </Pressable>
    );
  }
  return (
    <View testID={testID} className="flex-row items-center py-3">
      {content}
    </View>
  );
}

export function IconCircle({ emoji, tone = 'gray' }: { emoji: string; tone?: 'gray' | 'blue' }) {
  return (
    <View
      className={`h-10 w-10 items-center justify-center rounded-full ${tone === 'blue' ? 'bg-blue-50' : 'bg-gray-100'}`}
    >
      <Text className="text-lg">{emoji}</Text>
    </View>
  );
}

export function Empty({ title, description }: { title: string; description?: string }) {
  return (
    <View className="items-center py-6">
      <Text className="text-base font-medium text-gray-500">{title}</Text>
      {description ? (
        <Text className="mt-1 text-center text-sm text-gray-400">{description}</Text>
      ) : null}
    </View>
  );
}

export function Loading({ label = '불러오는 중' }: { label?: string }) {
  return (
    <View className="items-center py-6">
      <ActivityIndicator color="#3182F6" />
      <Text className="mt-2 text-sm text-gray-400">{label}</Text>
    </View>
  );
}

export function ErrorView({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  return (
    <View className="items-center py-6">
      <Text className="text-center text-sm text-gray-500">{errorMessage(error)}</Text>
      {onRetry ? (
        <Button label="다시 시도" variant="ghost" small onPress={onRetry} className="mt-2" />
      ) : null}
    </View>
  );
}

export function Banner({
  title,
  description,
  tone = 'blue',
  onPress,
  testID,
}: {
  title: string;
  description?: string;
  tone?: 'blue' | 'orange' | 'red' | 'gray';
  onPress?: () => void;
  testID?: string;
}) {
  const bg = { blue: 'bg-blue-50', orange: 'bg-orange-50', red: 'bg-red-50', gray: 'bg-gray-200' }[
    tone
  ];
  const fg = {
    blue: 'text-blue-700',
    orange: 'text-orange-700',
    red: 'text-red-600',
    gray: 'text-gray-700',
  }[tone];
  return (
    <Pressable
      testID={testID}
      disabled={!onPress}
      onPress={onPress}
      className={`rounded-2xl p-4 ${bg}`}
    >
      <Text className={`text-sm font-semibold ${fg}`}>{title}</Text>
      {description ? <Text className={`mt-1 text-sm ${fg} opacity-80`}>{description}</Text> : null}
    </Pressable>
  );
}

export function Field({
  label,
  error,
  ...props
}: TextInputProps & { label: string; error?: string | null }) {
  return (
    <View className="gap-1.5">
      <Text className="text-sm font-medium text-gray-500">{label}</Text>
      <TextInput
        placeholderTextColor="#B0B8C1"
        className="rounded-2xl bg-gray-100 px-4 py-3.5 text-base text-gray-900"
        accessibilityLabel={label}
        {...props}
      />
      {error ? <Text className="text-xs text-red-500">{error}</Text> : null}
    </View>
  );
}

export function Divider() {
  return <View className="h-px bg-gray-100" />;
}
