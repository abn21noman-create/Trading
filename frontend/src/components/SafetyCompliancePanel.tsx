import React, { useState } from 'react';
import {
  AlertTriangle,
  KeyRound,
  Lock,
  Scale,
  Server,
  ShieldCheck,
} from 'lucide-react';
import { api } from '../api/client';
import type { LiveBlockResponse } from '../types/trading';

interface SafetyCompliancePanelProps {
  onRefreshDashboard: () => Promise<void>;
}

export const SafetyCompliancePanel: React.FC<SafetyCompliancePanelProps> = ({
  onRefreshDashboard,
}) => {
  const [testing, setTesting] = useState(false);
  const [liveBlockResult, setLiveBlockResult] = useState<{
    status: number;
    payload: LiveBlockResponse;
  } | null>(null);

  const handleTestLiveBlock = async () => {
    setTesting(true);
    try {
      const res = await api.testLiveModeBlock();
      setLiveBlockResult(res);
      await onRefreshDashboard();
    } finally {
      setTesting(false);
    }
  };

  return (
    <div className="space-y-4">
      {/* Live Mode Hard Lock Verification */}
      <div className="rounded-xl border border-rose-500/35 bg-rose-500/10 p-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="flex items-center gap-2 text-sm font-bold text-rose-200">
              <Lock className="h-4 w-4 text-rose-400" />
              লাইভ মোড হার্ড-লক (ডিফল্টে এবং কোড-লেভেলে বন্ধ)
            </h2>
            <p className="mt-1 max-w-3xl text-xs leading-relaxed text-rose-100/85">
              এই প্রথম সংস্করণে কোনো বাস্তব ব্রোকার অর্ডার পাঠানোর কোড নেই। কেউ API দিয়ে লাইভ মোড
              চালু করার চেষ্টা করলেও ব্যাকএন্ড HTTP 403 দিয়ে ব্লক করবে এবং অডিট লগে ঘটনাটি লিপিবদ্ধ
              করবে। নিচের বাটন চেপে নিজেই এটি যাচাই করতে পারেন।
            </p>
          </div>
          <button
            type="button"
            disabled={testing}
            onClick={handleTestLiveBlock}
            className="shrink-0 rounded-lg border border-rose-400/50 bg-rose-600/80 px-3.5 py-2 text-xs font-bold text-white transition hover:bg-rose-500 disabled:opacity-40"
          >
            {testing ? 'যাচাই হচ্ছে...' : 'লাইভ মোড ব্লক টেস্ট করুন (HTTP 403)'}
          </button>
        </div>

        {liveBlockResult && (
          <div className="mt-3 rounded-lg border border-slate-800 bg-[#0b1120] p-3 text-xs">
            <div className="flex items-center gap-2 font-bold text-rose-300">
              <ShieldCheck className="h-4 w-4 text-emerald-400" />
              সার্ভার রেসপন্স: HTTP {liveBlockResult.status} ({liveBlockResult.payload.error_code}) — নিরাপদে ব্লক হয়েছে!
            </div>
            <p className="mt-1 text-slate-300">{liveBlockResult.payload.message_bn}</p>
            <ul className="mt-2 list-disc space-y-1 pl-5 text-slate-400">
              {liveBlockResult.payload.required_gates.map((gate, i) => (
                <li key={i}>{gate}</li>
              ))}
            </ul>
          </div>
        )}
      </div>

      {/* 3 Cards: Bangladesh Compliance, API Key Security, Split Hosting */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        {/* Bangladesh Compliance */}
        <div className="rounded-xl border border-slate-800 bg-[#111827] p-4">
          <h3 className="flex items-center gap-2 text-sm font-bold text-white">
            <Scale className="h-4 w-4 text-amber-400" />
            বাংলাদেশ কমপ্লায়েন্স ও আইনগত সতর্কতা
          </h3>
          <ul className="mt-3 space-y-2 text-xs leading-relaxed text-slate-300">
            <li>
              <strong className="text-amber-300">ক্রিপ্টো ও রিটেইল ফরেক্স:</strong> বাংলাদেশ ব্যাংকের
              সার্কুলার ও FERA 1947 অনুযায়ী বাংলাদেশে অননুমোদিত ক্রিপ্টো লেনদেন এবং ব্যক্তিপর্যায়ে
              আন্তর্জাতিক মার্জিন ফরেক্স/বৈদেশিক মুদ্রা পাঠানো নিষিদ্ধ বা কঠোরভাবে নিয়ন্ত্রিত।
            </li>
            <li>
              <strong className="text-cyan-300">স্থানীয় শেয়ার বাজার (DSE/CSE):</strong> BSEC
              দ্বারা নিয়ন্ত্রিত। রিটেইল অটোমেটেড অর্ডার API ব্যবহারের আগে লাইসেন্সপ্রাপ্ত TREC
              ব্রোকার ও BSEC নিয়মাবলি যাচাই করা বাধ্যতামূলক।
            </li>
            <li>
              <strong className="text-emerald-300">এখন করণীয়:</strong> সম্পূর্ণ অফলাইন/সিমুলেটেড
              পেপার-ট্রেডিংয়ে শিখুন ও পরীক্ষা করুন। কোনো বাস্তব অ্যাকাউন্ট সংযোগের আগে আইনগত বৈধতা
              নিশ্চিত করুন।
            </li>
          </ul>
          <p className="mt-3 text-[11px] text-slate-500">
            * এটি শিক্ষামূলক তথ্য, কোনো আইনি বা বিনিয়োগ পরামর্শ নয়।
          </p>
        </div>

        {/* API Key & Secret Hygiene */}
        <div className="rounded-xl border border-slate-800 bg-[#111827] p-4">
          <h3 className="flex items-center gap-2 text-sm font-bold text-white">
            <KeyRound className="h-4 w-4 text-cyan-400" />
            API Key ও সিক্রেট নিরাপত্তা নীতি
          </h3>
          <ul className="mt-3 space-y-2 text-xs leading-relaxed text-slate-300">
            <li>
              <strong className="text-rose-300">কখনো Withdrawal Permission নয়:</strong> ভবিষ্যতে
              কোনো বৈধ এক্সচেঞ্জ/ব্রোকার API Key তৈরি করলে তাতে কখনোই উত্তোলন (Withdrawal / Transfer)
              অনুমতি দেবেন না।
            </li>
            <li>
              <strong className="text-cyan-300">কখনো চ্যাট বা Git-এ নয়:</strong> কোনো API Key,
              পাসওয়ার্ড বা প্রাইভেট টোকেন সোর্স কোডে, GitHub-এ বা চ্যাটে লিখবেন না—শুধু সার্ভারের
              encrypted environment secrets (`.env` gitignored) ব্যবহার করুন।
            </li>
            <li>
              <strong className="text-emerald-300">IP Whitelist ও ন্যূনতম অনুমতি:</strong> কেবল
              নির্দিষ্ট Worker সার্ভারের IP অনুমোদন করুন এবং ফ্রন্টএন্ডে কখনো ব্রোকার কী রাখবেন না।
            </li>
          </ul>
        </div>

        {/* Vercel vs Background Worker */}
        <div className="rounded-xl border border-slate-800 bg-[#111827] p-4">
          <h3 className="flex items-center gap-2 text-sm font-bold text-white">
            <Server className="h-4 w-4 text-violet-400" />
            Vercel বনাম Background Worker হোস্টিং
          </h3>
          <ul className="mt-3 space-y-2 text-xs leading-relaxed text-slate-300">
            <li>
              <strong className="text-cyan-300">Vercel (শুধু Frontend):</strong> এই React ড্যাশবোর্ডটি
              (`frontend/`) Vercel-এ সহজে ডিপ্লয় করা যাবে। তবে Vercel serverless হওয়ায় সেখানে
              নিরবচ্ছিন্ন ট্রেডিং লুপ চালানো যাবে না।
            </li>
            <li>
              <strong className="text-violet-300">আলাদা Worker হোস্টিং:</strong> ব্যাকএন্ড API
              (`backend/app/main.py`) এবং নিরবচ্ছিন্ন ওয়ার্কার (`backend/app/worker.py`) চালাতে
              <strong> Railway, Render Background Worker, Fly.io বা Linux VPS</strong> ব্যবহার করুন।
            </li>
            <li>
              <strong className="text-emerald-300">ডাটাবেস (Supabase):</strong> লোকালে SQLite
              চলে; প্রোডাকশনে `supabase/migrations/001_initial_schema.sql` চালিয়ে Supabase
              PostgreSQL সংযুক্ত করতে পারবেন।
            </li>
          </ul>
        </div>
      </div>

      {/* Honest Risk Warning */}
      <div className="flex items-start gap-3 rounded-xl border border-amber-500/30 bg-amber-500/10 p-4 text-xs text-amber-100">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
        <div>
          <strong className="text-amber-200">ঝুঁকি ও লাভের বাস্তবতা:</strong> অটোমেটেড বা RL
          ট্রেডিং সিস্টেম কখনোই নিশ্চিত লাভ দিতে পারে না। অতীত ব্যাকটেস্টে ভালো দেখালেও লাইভ মার্কেটে
          স্লিপেজ, রেজিম পরিবর্তন ও অপ্রত্যাশিত ক্ষতির ঝুঁকি থাকে। আপনার স্পষ্ট অনুমতি ছাড়া এই
          সিস্টেম কখনোই বাস্তব অর্ডার পাঠাবে না।
        </div>
      </div>
    </div>
  );
};
