import { test } from 'node:test';
import assert from 'node:assert/strict';

import type { ControllerItem } from '../src/types/interface.ts';
import {
  WEB_CLOUD_WINDOW_FILTER,
  buildDesktopWindowControllerConfig,
  getDesktopWindowFilters,
} from '../src/utils/controller.ts';

test('WebCloud selection uses the page session even when a native window was previously selected', () => {
  const controller: ControllerItem = {
    name: 'MacOS-WebCloud',
    type: 'MacOS',
    display_short_side: 720,
    macos: {
      input: 'WebCloud',
      screencap: 'ScreenCaptureKit',
      webcloud_launcher: '/workspace/tools/prepare_webcloud.py',
    },
  };

  assert.deepEqual(getDesktopWindowFilters(controller), {
    classRegex: WEB_CLOUD_WINDOW_FILTER,
  });
  assert.deepEqual(buildDesktopWindowControllerConfig(controller, 12345), {
    type: 'MacOS',
    handle: 0,
    screencap_method: 1,
    input_method: 65536,
    webcloud_launcher: '/workspace/tools/prepare_webcloud.py',
    display_short_side: 720,
  });
});

test('native Mac controllers keep their window and input method', () => {
  const controller: ControllerItem = {
    name: 'MacOS-Background',
    type: 'MacOS',
    macos: { input: 'PostToPid', screencap: 'ScreenCaptureKit', title_regex: 'Endfield' },
  };

  assert.deepEqual(getDesktopWindowFilters(controller), {
    classRegex: undefined,
    titleRegex: 'Endfield',
  });
  assert.deepEqual(buildDesktopWindowControllerConfig(controller, 12345), {
    type: 'MacOS',
    handle: 12345,
    screencap_method: 1,
    input_method: 2,
    display_short_side: undefined,
  });
});
