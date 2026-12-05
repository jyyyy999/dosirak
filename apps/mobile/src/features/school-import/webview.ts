/**
 * react-native-webview 14.0.1의 타입은 `WebView<P = undefined>`라서 strict에서 props가 never가 된다.
 * P를 object로 고정한 같은 컴포넌트를 쓴다(런타임은 그대로).
 */
import { WebView as RawWebView } from 'react-native-webview';

export const WebView = RawWebView<object>;
export type WebViewRef = RawWebView<object>;
