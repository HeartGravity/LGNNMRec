<script setup lang="ts">
import { ArrowDown, UsersRound } from "lucide-vue-next";
import { computed, defineAsyncComponent, nextTick, ref, watch } from "vue";
import { useRoute } from "vue-router";
import type { ArchiveFacet, TasteProfile } from "../api/archive";
import { errorMessage } from "../api/client";
import { preferenceRevision } from "../api/preferences";
import {
  accountContext,
  enterAsGuest,
  session,
  sessionApi,
} from "../api/session";
import ArchivePruning from "../components/ArchivePruning.vue";
import ArchiveTimeline from "../components/ArchiveTimeline.vue";
import { vArchiveReveal } from "../components/archiveMotion";
import RequestState from "../components/RequestState.vue";
import { viewRevision } from "../composables/useMovieVisit";
import { useRequest } from "../composables/useRequest";
import "./archive.css";

const ArchiveTaste = defineAsyncComponent(
  () => import("../components/ArchiveTaste.vue"),
);
const route = useRoute();
const guestBusy = ref(false);
const guestError = ref("");
const facet = ref<ArchiveFacet | null>(null);
const timeline = ref<InstanceType<typeof ArchiveTimeline>>();
watch(
  accountContext,
  () => {
    facet.value = null;
  },
  { flush: "sync" },
);
const identity = computed(
  () => session.me?.persona?.display_name || session.me?.user.display_name,
);
const identityTag = computed(
  () =>
    session.me?.persona?.persona_tag ||
    (session.me?.user.account_type === "guest" ? "访客" : "个人档案"),
);

const report = useRequest(
  () => [accountContext.value, preferenceRevision.value, viewRevision.value],
  (signal) =>
    accountContext.value
      ? sessionApi<TasteProfile>("/me/profile/taste", {
          signal,
          params: { top_people: 5, top_unrated: 6 },
        })
      : Promise.resolve(null),
  () => accountContext.value,
);

async function openGuest() {
  if (guestBusy.value) return;
  guestBusy.value = true;
  guestError.value = "";
  try {
    await enterAsGuest();
  } catch (cause) {
    guestError.value = errorMessage(cause, "暂时无法开启访客档案。");
  } finally {
    guestBusy.value = false;
  }
}

function jumpToTimeline() {
  timeline.value?.reveal();
}

async function selectFacet(value: ArchiveFacet) {
  facet.value = value;
  await nextTick();
  jumpToTimeline();
}
</script>

<template>
  <div class="archive-page content-page">
    <header class="archive-page__heading">
      <div>
        <div class="archive-page__title">
          <h1>观影档案</h1>
        </div>
        <p v-if="identity" class="archive-identity">
          {{ identity }} <span>{{ identityTag }}</span>
        </p>
        <p v-else class="muted">回顾电影、人和片刻，了解自己的观影口味。</p>
      </div>
      <button
        v-if="session.me"
        class="button-subtle"
        type="button"
        aria-controls="archive-timeline"
        @click="jumpToTimeline"
      >
        浏览足迹 <ArrowDown :size="16" aria-hidden="true" />
      </button>
    </header>

    <RequestState v-if="session.restoring" loading />
    <section
      v-else-if="!session.me"
      class="archive-signin surface"
      aria-labelledby="archive-signin-title"
    >
      <UsersRound :size="30" aria-hidden="true" />
      <h2 id="archive-signin-title">开启你的观影档案</h2>
      <p class="muted">登录或开启访客会话，开始记录浏览、喜欢和评分。</p>
      <div class="archive-signin__actions">
        <RouterLink
          class="button-primary"
          :to="{ name: 'account', query: { next: route.fullPath } }"
          >登录 / 注册</RouterLink
        >
        <button
          type="button"
          class="button-subtle"
          :disabled="guestBusy"
          @click="openGuest"
        >
          以访客体验
        </button>
      </div>
      <p v-if="guestError" class="inline-error" role="alert">
        {{ guestError }}
      </p>
    </section>
    <template v-else>
      <RequestState
        v-if="!report.data.value || report.error.value"
        :loading="report.loading.value"
        :error="report.error.value"
        @retry="report.retry"
      />
      <ArchiveTaste
        v-else
        :key="accountContext"
        :report="report.data.value"
        :facet="facet"
        @facet="selectFacet"
      />
      <ArchivePruning
        v-if="session.me.persona"
        v-archive-reveal
        :persona="session.me.persona"
      />
      <ArchiveTimeline
        ref="timeline"
        :facet="facet"
        @clear-facet="facet = null"
      />
    </template>
  </div>
</template>
