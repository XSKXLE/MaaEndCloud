#include <AppKit/AppKit.h>
#include <ApplicationServices/ApplicationServices.h>
#include <filesystem>
#include <opencv2/imgcodecs.hpp>

#include "MaaControlUnit/MacOSControlUnitAPI.h"

static uint32_t game_window()
{
    NSArray* windows = (NSArray*)CGWindowListCopyWindowInfo(kCGWindowListOptionAll, kCGNullWindowID);
    uint32_t found = 0;
    double largest_area = 0;
    NSMutableArray* candidates = [NSMutableArray array];
    for (NSDictionary* window in windows) {
        const int pid = [window[(id)kCGWindowOwnerPID] intValue];
        NSRunningApplication* app = [NSRunningApplication runningApplicationWithProcessIdentifier:pid];
        if (![app.bundleIdentifier isEqualToString:@"com.hypergryph.cloud.endfield"]
            || [window[(id)kCGWindowLayer] intValue] != 0) {
            continue;
        }
        CGRect bounds = CGRectZero;
        CGRectMakeWithDictionaryRepresentation((CFDictionaryRef)window[(id)kCGWindowBounds], &bounds);
        [candidates addObject:@{ @"id": window[(id)kCGWindowNumber], @"width": @(bounds.size.width),
                                @"height": @(bounds.size.height), @"title": window[(id)kCGWindowName] ?: @"" }];
        if (bounds.size.width < 640 || bounds.size.height < 360 || bounds.size.width <= bounds.size.height) {
            continue;
        }
        const double area = bounds.size.width * bounds.size.height;
        if (area > largest_area) {
            largest_area = area;
            found = [window[(id)kCGWindowNumber] unsignedIntValue];
        }
        else if (area == largest_area) {
            found = 0;
        }
    }
    NSData* diagnostic = [NSJSONSerialization dataWithJSONObject:candidates options:NSJSONWritingPrettyPrinted error:nil];
    [diagnostic writeToFile:@CLOUD_DEV_ROOT "/outputs/window-discovery.json" atomically:YES];
    [windows release];
    return found;
}

@interface CloudDev : NSObject <NSApplicationDelegate>
@property(retain) NSWindow* window;
@property(retain) NSTextField* status;
@property(retain) NSButton* capture;
@property(retain) NSImageView* preview;
@end

@implementation CloudDev
- (void)applicationDidFinishLaunching:(NSNotification*)notification
{
    (void)notification;
    self.window = [[[NSWindow alloc] initWithContentRect:NSMakeRect(0, 0, 900, 680)
        styleMask:NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskMiniaturizable | NSWindowStyleMaskResizable
        backing:NSBackingStoreBuffered defer:NO] autorelease];
    self.window.title = @"MaaEnd 云客户端适配验证";
    NSView* content = self.window.contentView;
    self.status = [NSTextField wrappingLabelWithString:@"独立开发验证器：只读截图，不执行日常或发送游戏输入。"];
    self.status.frame = NSMakeRect(20, 605, 860, 55);
    [content addSubview:self.status];
    NSButton* check = [NSButton buttonWithTitle:@"检查权限状态" target:self action:@selector(check:)];
    check.frame = NSMakeRect(20, 565, 140, 32);
    [content addSubview:check];
    NSButton* authorize = [NSButton buttonWithTitle:@"请求录屏权限" target:self action:@selector(authorize:)];
    authorize.frame = NSMakeRect(175, 565, 140, 32);
    [content addSubview:authorize];
    self.capture = [NSButton buttonWithTitle:@"获取一张游戏截图" target:self action:@selector(capture:)];
    self.capture.frame = NSMakeRect(330, 565, 180, 32);
    [content addSubview:self.capture];
    self.preview = [[[NSImageView alloc] initWithFrame:NSMakeRect(20, 20, 860, 530)] autorelease];
    self.preview.imageScaling = NSImageScaleProportionallyUpOrDown;
    self.preview.autoresizingMask = NSViewWidthSizable | NSViewHeightSizable;
    [content addSubview:self.preview];
    [self.window center];
    [self.window makeKeyAndOrderFront:nil];
    [NSApp activateIgnoringOtherApps:YES];
}

- (void)check:(id)sender
{
    (void)sender;
    self.status.stringValue = CGPreflightScreenCaptureAccess()
        ? @"此开发验证器已有录屏权限；未发起截图。"
        : @"此开发验证器尚无录屏权限；未发起截图。";
}

- (void)authorize:(id)sender
{
    (void)sender;
    CGRequestScreenCaptureAccess();
    [self check:nil];
}

- (void)capture:(id)sender
{
    (void)sender;
    if (!CGPreflightScreenCaptureAccess()) {
        self.status.stringValue = @"缺少录屏权限，已停止。不会自动请求权限或重试截图。";
        return;
    }
    self.capture.enabled = NO;
    self.status.stringValue = @"正在通过修改后的 Maa 控制器获取一张截图……";
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        @autoreleasepool {
            const uint32_t wid = game_window();
            cv::Mat image;
            bool captured = false;
            if (wid) {
                auto unit = MaaMacOSControlUnitCreate(wid, MaaMacOSScreencapMethod_ScreenCaptureKit, MaaMacOSInputMethod_None);
                captured = unit && unit->connect() && unit->screencap(image);
                MaaMacOSControlUnitDestroy(unit);
            }
            NSString* message;
            NSString* path = [NSString stringWithUTF8String:CLOUD_DEV_ROOT "/outputs/runtime-native.png"];
            if (captured && !image.empty() && cv::imwrite(path.UTF8String, image)) {
                message = [NSString stringWithFormat:@"已保存 %d×%d 等比截图。尚未执行任何日常任务。", image.cols, image.rows];
            }
            else {
                message = wid ? @"截图失败，已停止；没有重试。" : @"未找到唯一的完整游戏窗口，已停止。";
            }
            dispatch_async(dispatch_get_main_queue(), ^{
                self.capture.enabled = YES;
                self.status.stringValue = message;
                if (captured) {
                    self.preview.image = [[[NSImage alloc] initWithContentsOfFile:path] autorelease];
                }
            });
        }
    });
}

- (BOOL)applicationShouldTerminateAfterLastWindowClosed:(NSApplication*)sender
{
    (void)sender;
    return YES;
}
@end

extern "C" int CloudDevRun()
{
    @autoreleasepool {
        std::filesystem::current_path(CLOUD_DEV_ROOT);
        setenv("MAA_MACOS_CLOUD_VIEWPORT", "native-width1280", 1);
        NSApplication* app = [NSApplication sharedApplication];
        app.activationPolicy = NSApplicationActivationPolicyRegular;
        CloudDev* delegate = [[CloudDev alloc] init];
        app.delegate = delegate;
        [app run];
        [delegate release];
    }
    return 0;
}
