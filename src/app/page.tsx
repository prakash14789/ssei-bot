"use client";

import React, { useState } from "react";
import { Mic, GraduationCap, Award, BookOpen, Users, ArrowRight, Sparkles } from "lucide-react";
import VoiceAvatarModal from "@/components/VoiceAvatarModal";

const PROGRAMS = [
  {
    title: "CFA® Program",
    badge: "Most Popular",
    desc: "Comprehensive Level I, II & III preparation led by Sanjay Saraf with deep conceptual clarity and exam-focused practice.",
    icon: Award,
  },
  {
    title: "FRM® Certification",
    badge: "Risk & Finance",
    desc: "Master quantitative risk management, market risk, and credit risk for global financial institutions.",
    icon: GraduationCap,
  },
  {
    title: "CA & Finance",
    badge: "Core Mastery",
    desc: "Structured coaching for CA Final SFM/AFM, financial modeling, and corporate valuation.",
    icon: BookOpen,
  },
];

export default function HomePage() {
  const [isAvatarOpen, setIsAvatarOpen] = useState(false);

  return (
    <div className="min-h-screen bg-white text-slate-900 flex flex-col">
      {/* Top Navbar */}
      <header className="sticky top-0 z-40 bg-white/90 backdrop-blur border-b border-slate-200">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="w-9 h-9 rounded-lg bg-amber-500 text-slate-950 font-bold flex items-center justify-center text-lg">
              S
            </div>
            <div>
              <span className="font-bold text-lg tracking-tight text-slate-900">SSEI</span>
              <span className="hidden sm:inline text-xs text-slate-500 ml-2">
                Sanjay Saraf Educational Institute
              </span>
            </div>
          </div>

          <nav className="hidden md:flex items-center gap-6 text-sm font-medium text-slate-600">
            <a href="#programs" className="hover:text-slate-900 transition">Programs</a>
            <a href="#why-ssei" className="hover:text-slate-900 transition">Why SSEI</a>
            <a href="https://ssei.co.in" target="_blank" rel="noreferrer" className="hover:text-slate-900 transition">
              Official Site
            </a>
          </nav>

          <button
            onClick={() => setIsAvatarOpen(true)}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-full bg-slate-900 hover:bg-slate-800 text-white text-sm font-medium transition shadow-sm cursor-pointer"
          >
            <Mic className="w-4 h-4 text-amber-400" />
            Talk to SSEI AI
          </button>
        </div>
      </header>

      {/* Hero Section */}
      <main className="flex-1">
        <section className="relative overflow-hidden bg-gradient-to-br from-slate-950 via-slate-900 to-slate-800 text-white">
          <div className="max-w-6xl mx-auto px-4 sm:px-6 py-20 sm:py-28 grid md:grid-cols-2 gap-12 items-center">
            <div className="space-y-6">
              <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-amber-500/15 border border-amber-400/30 text-amber-300 text-xs font-medium">
                <Sparkles className="w-3.5 h-3.5" />
                Live Interactive Voice Counselor
              </div>

              <h1 className="text-4xl sm:text-5xl font-bold tracking-tight leading-tight">
                Master Global Finance with{" "}
                <span className="text-amber-400">Sanjay Saraf</span>
              </h1>

              <p className="text-slate-300 text-base sm:text-lg leading-relaxed max-w-xl">
                Explore CFA, FRM, and CA programs at SSEI. Have questions about syllabus,
                batches, or study modes? Click below and speak directly with our AI counselor.
              </p>

              <div className="flex flex-wrap items-center gap-4 pt-2">
                <button
                  onClick={() => setIsAvatarOpen(true)}
                  className="inline-flex items-center gap-3 px-6 py-3.5 rounded-full bg-amber-500 hover:bg-amber-400 text-slate-950 font-semibold text-base transition shadow-lg shadow-amber-500/25 cursor-pointer"
                >
                  <Mic className="w-5 h-5" />
                  Start Voice Conversation
                </button>

                <a
                  href="#programs"
                  className="inline-flex items-center gap-1.5 px-5 py-3.5 rounded-full border border-slate-700 hover:border-slate-500 text-slate-200 text-sm font-medium transition"
                >
                  Explore Programs
                  <ArrowRight className="w-4 h-4" />
                </a>
              </div>
            </div>

            {/* Right-side interactive card */}
            <div className="bg-slate-900/80 border border-slate-700/80 rounded-2xl p-6 sm:p-8 space-y-5 shadow-2xl">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold uppercase tracking-wider text-amber-400">
                  Instant Voice Support
                </span>
                <span className="text-xs text-emerald-400 flex items-center gap-1.5">
                  <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
                  Online
                </span>
              </div>
              <h3 className="text-xl font-semibold">
                Ask about courses, fees, or exam strategy
              </h3>
              <p className="text-sm text-slate-400 leading-relaxed">
                No forms, no waiting. Click the mic button to speak naturally with our
                Simli-powered talking avatar backed by SSEI&apos;s knowledge base.
              </p>
              <button
                onClick={() => setIsAvatarOpen(true)}
                className="w-full py-3 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-600 text-white text-sm font-medium flex items-center justify-center gap-2 transition cursor-pointer"
              >
                <Mic className="w-4 h-4 text-amber-400" />
                Click to Talk Now
              </button>
            </div>
          </div>
        </section>

        {/* Programs Section */}
        <section id="programs" className="max-w-6xl mx-auto px-4 sm:px-6 py-16 sm:py-20">
          <div className="text-center max-w-2xl mx-auto mb-12 space-y-3">
            <h2 className="text-3xl font-bold tracking-tight">Flagship Programs</h2>
            <p className="text-slate-600">
              Structured, concept-first finance education trusted by thousands of aspirants.
            </p>
          </div>

          <div className="grid md:grid-cols-3 gap-6">
            {PROGRAMS.map((prog) => {
              const Icon = prog.icon;
              return (
                <div
                  key={prog.title}
                  className="rounded-2xl border border-slate-200 p-6 hover:shadow-lg transition bg-white flex flex-col justify-between"
                >
                  <div className="space-y-4">
                    <div className="flex items-center justify-between">
                      <div className="w-10 h-10 rounded-xl bg-amber-50 text-amber-600 flex items-center justify-center">
                        <Icon className="w-5 h-5" />
                      </div>
                      <span className="text-xs font-medium px-2.5 py-1 rounded-full bg-slate-100 text-slate-700">
                        {prog.badge}
                      </span>
                    </div>
                    <h3 className="text-lg font-semibold">{prog.title}</h3>
                    <p className="text-sm text-slate-600 leading-relaxed">{prog.desc}</p>
                  </div>
                  <button
                    onClick={() => setIsAvatarOpen(true)}
                    className="mt-6 inline-flex items-center gap-1.5 text-sm font-medium text-amber-600 hover:text-amber-700 cursor-pointer"
                  >
                    Ask AI about {prog.title.split(" ")[0]}
                    <ArrowRight className="w-4 h-4" />
                  </button>
                </div>
              );
            })}
          </div>
        </section>

        {/* Why SSEI */}
        <section id="why-ssei" className="bg-slate-50 border-t border-slate-200 py-16">
          <div className="max-w-6xl mx-auto px-4 sm:px-6 grid sm:grid-cols-3 gap-8 text-center">
            <div className="space-y-2">
              <Users className="w-7 h-7 text-amber-500 mx-auto" />
              <h4 className="font-semibold">Expert Mentorship</h4>
              <p className="text-sm text-slate-600">
                Learn directly from Sanjay Saraf and experienced finance educators.
              </p>
            </div>
            <div className="space-y-2">
              <BookOpen className="w-7 h-7 text-amber-500 mx-auto" />
              <h4 className="font-semibold">Flexible Learning</h4>
              <p className="text-sm text-slate-600">
                Live online classes, recorded lectures, and dedicated doubt-solving.
              </p>
            </div>
            <div className="space-y-2">
              <Award className="w-7 h-7 text-amber-500 mx-auto" />
              <h4 className="font-semibold">Proven Track Record</h4>
              <p className="text-sm text-slate-600">
                Consistent top results across CFA, FRM, and CA examinations.
              </p>
            </div>
          </div>
        </section>
      </main>

      {/* Floating Action Button */}
      <button
        onClick={() => setIsAvatarOpen(true)}
        aria-label="Talk to SSEI AI"
        className="fixed bottom-6 right-6 z-40 flex items-center gap-2.5 px-5 py-3.5 rounded-full bg-amber-500 hover:bg-amber-400 text-slate-950 font-semibold shadow-xl shadow-amber-500/30 transition cursor-pointer"
      >
        <Mic className="w-5 h-5" />
        <span className="hidden sm:inline">Talk to SSEI</span>
      </button>

      {/* Voice Avatar Modal */}
      <VoiceAvatarModal
        isOpen={isAvatarOpen}
        onClose={() => setIsAvatarOpen(false)}
      />
    </div>
  );
}
