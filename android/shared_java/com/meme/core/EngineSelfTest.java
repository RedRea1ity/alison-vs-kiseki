package com.meme.core;

import java.io.FileInputStream;
import java.io.InputStream;
import java.nio.file.Path;
import java.nio.file.Paths;

/**
 * Desktop JVM verification suite for MiniSegmenter, AlisonEngine, and KisekiEngine.
 */
public final class EngineSelfTest {

    private static void check(boolean cond, String msg) {
        if (!cond) {
            throw new AssertionError("FAILED: " + msg);
        }
    }

    public static void main(String[] args) throws Exception {
        Path dictPath = args.length > 0
                ? Paths.get(args[0])
                : Paths.get("android/shared_assets/dict_mini.tsv");
        MiniSegmenter seg = new MiniSegmenter();
        try (InputStream is = new FileInputStream(dictPath.toFile())) {
            seg.load(is);
        }
        check(seg.size() > 10000, "dict_mini size > 10000, got " + seg.size());

        // 1. AlisonEngine tests
        AlisonEngine alison = new AlisonEngine(seg);
        String alisonInput = "@张三 兄弟你昨晚在群里发的那段话差点把我CPU干烧了 [捂脸] https://example.com";
        AlisonEngine.InfectionResult ar = alison.infect(
                alisonInput,
                AlisonEngine.DEFAULT_TARGET,
                "standard",
                null,
                true,
                true,
                true,
                true,
                42L);
        check(ar.replacedCount >= 1, "alison replacedCount >= 1");
        check(ar.infected.contains(AlisonEngine.DEFAULT_TARGET), "alison contains target");
        check(ar.infected.contains("@张三"), "alison keeps @mention");
        check(ar.infected.contains("[捂脸]"), "alison keeps [捂脸]");
        check(ar.infected.contains("https://example.com"), "alison keeps url");
        check(AlisonEngine.isMostlyTarget("艾莉森·埃尔卡特的艾莉森·埃尔卡特", AlisonEngine.DEFAULT_TARGET),
                "isMostlyTarget detects saturation");

        // 2. KisekiEngine tests
        KisekiEngine kiseki = new KisekiEngine(seg);
        check("greeting".equals(kiseki.detectScene("好久没见，你还好吗？")), "scene greeting");
        check("work".equals(kiseki.detectScene("让产品部和工程部下周把方案定下来。")), "scene work");
        check("casual".equals(kiseki.detectScene("今天天气不错。")), "scene casual");
        check("brushoff".equals(kiseki.detectScene("好的")), "scene brushoff");

        KisekiEngine.KisekiResult krWork = kiseki.transform(
                "让产品部和工程部下周把方案定下来。",
                "standard", "auto", true, true, true, 42L);
        check(krWork.parties.contains("产品部") && krWork.parties.contains("工程部"),
                "kiseki extracts 产品部 & 工程部: " + krWork.parties);
        check(krWork.transformed.contains("产品部、工程部"), "kiseki roll-call in output");
        check(!krWork.transformed.contains("噬身之蛇"), "no fake trails faction");

        KisekiEngine.KisekiResult krChat = kiseki.transform(
                "兄弟你昨晚在群里发的那段话差点把我CPU干烧了 [捂脸]",
                "standard", "auto", true, false, true, 9L);
        check(krChat.transformed.contains("[捂脸]"), "kiseki preserves [捂脸]");
        check(!krChat.transformed.contains("まさか"), "allowJapanese=false respected");

        // 3. SemverUtil dual-track checks
        check("1.1.1".equals(SemverUtil.stripTrackPrefix("alison-v1.1.1", "alison-v")), "strip alison prefix");
        check("1.2.0".equals(SemverUtil.stripTrackPrefix("kiseki-v1.2.0-hotfix", "kiseki-v")), "strip kiseki prefix");
        check(SemverUtil.compareVersions("1.2.0", "1.1.1") > 0, "1.2.0 > 1.1.1");
        check(SemverUtil.compareVersions("1.1.1", "1.1.1") == 0, "1.1.1 == 1.1.1");
        check(SemverUtil.compareVersions("1.1.0", "1.1.1") < 0, "1.1.0 < 1.1.1");

        System.out.println("JVM EngineSelfTest PASSED (dict=" + seg.size() + ")");
        System.out.println("  Alison sample: " + ar.infected);
        System.out.println("  Kiseki sample: " + krWork.transformed.replace("\n", " / "));
    }
}
