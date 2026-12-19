package lab.rumble;

import java.util.Locale;

// UI language for messages built in Java: Russian on Russian phones, English otherwise; the page can override it.
final class L {
    static volatile boolean ru = "ru".equals(Locale.getDefault().getLanguage());

    static String t(String ru, String en) { return L.ru ? ru : en; }
}
