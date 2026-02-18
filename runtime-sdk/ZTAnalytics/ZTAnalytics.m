//
//  ZTAnalytics.m
//  ZTAnalytics
//
//  Main SDK implementation
//

#import "ZTAnalytics.h"

#define ZT_ANALYTICS_VERSION @"1.0.0"

#pragma mark - Configuration

@implementation ZTAnalyticsConfiguration

+ (instancetype)defaultConfiguration {
    ZTAnalyticsConfiguration *config = [[ZTAnalyticsConfiguration alloc] init];
    config.apiEndpoint = @"https://analytics.example.com/v1/events";
    config.enableScreenTracking = YES;
    config.enableInteractionTracking = YES;
    config.enableCrashReporting = YES;
    config.enablePerformanceMonitoring = YES;
    config.batchSize = 20;
    config.flushInterval = 30.0;
    config.debugLogging = NO;
    return config;
}

@end

#pragma mark - Analytics SDK

@interface ZTAnalytics ()

@property (nonatomic, strong, nullable) ZTAnalyticsConfiguration *config;
@property (nonatomic, assign) BOOL running;
@property (nonatomic, copy, nullable) NSString *userId;
@property (nonatomic, strong) NSMutableDictionary *userProperties;
@property (nonatomic, strong) NSTimer *flushTimer;

@end

@implementation ZTAnalytics

#pragma mark - Singleton

+ (instancetype)sharedInstance {
    static ZTAnalytics *sharedInstance = nil;
    static dispatch_once_t onceToken;
    dispatch_once(&onceToken, ^{
        sharedInstance = [[self alloc] init];
    });
    return sharedInstance;
}

- (instancetype)init {
    self = [super init];
    if (self) {
        _running = NO;
        _userProperties = [NSMutableDictionary dictionary];
        
        // Register for app lifecycle notifications
        [[NSNotificationCenter defaultCenter] addObserver:self
                                                 selector:@selector(applicationDidBecomeActive:)
                                                     name:UIApplicationDidBecomeActiveNotification
                                                   object:nil];
        
        [[NSNotificationCenter defaultCenter] addObserver:self
                                                 selector:@selector(applicationWillResignActive:)
                                                     name:UIApplicationWillResignActiveNotification
                                                   object:nil];
        
        [[NSNotificationCenter defaultCenter] addObserver:self
                                                 selector:@selector(applicationWillTerminate:)
                                                     name:UIApplicationWillTerminateNotification
                                                   object:nil];
    }
    return self;
}

- (void)dealloc {
    [[NSNotificationCenter defaultCenter] removeObserver:self];
}

#pragma mark - Public Methods

+ (void)startWithConfiguration:(ZTAnalyticsConfiguration *)configuration {
    ZTAnalytics *instance = [ZTAnalytics sharedInstance];
    
    if (instance.running) {
        NSLog(@"[ZTAnalytics] Already running");
        return;
    }
    
    instance.config = configuration;
    
    NSLog(@"===========================================");
    NSLog(@"[ZTAnalytics] Starting v%@", ZT_ANALYTICS_VERSION);
    NSLog(@"[ZTAnalytics] API Endpoint: %@", configuration.apiEndpoint);
    NSLog(@"===========================================");
    
    // Start automatic tracking
    if (configuration.enableScreenTracking) {
        [[ZTScreenTracker sharedTracker] startTracking];
    }
    
    if (configuration.enableInteractionTracking) {
        [[ZTInteractionTracker sharedTracker] startTracking];
    }
    
    // Setup flush timer
    if (configuration.flushInterval > 0) {
        instance.flushTimer = [NSTimer scheduledTimerWithTimeInterval:configuration.flushInterval
                                                               target:instance
                                                             selector:@selector(flushTimerFired:)
                                                             userInfo:nil
                                                              repeats:YES];
    }
    
    instance.running = YES;
    
    // Track SDK initialization
    [self trackEvent:@"zt_sdk_initialized" properties:@{
        @"version": ZT_ANALYTICS_VERSION,
        @"screen_tracking": @(configuration.enableScreenTracking),
        @"interaction_tracking": @(configuration.enableInteractionTracking)
    }];
}

+ (void)startWithAPIEndpoint:(NSString *)apiEndpoint {
    ZTAnalyticsConfiguration *config = [ZTAnalyticsConfiguration defaultConfiguration];
    config.apiEndpoint = apiEndpoint;
    [self startWithConfiguration:config];
}

+ (void)stop {
    ZTAnalytics *instance = [ZTAnalytics sharedInstance];
    
    if (!instance.running) {
        return;
    }
    
    NSLog(@"[ZTAnalytics] Stopping");
    
    // Flush remaining events
    [self flush];
    
    // Stop tracking
    [[ZTScreenTracker sharedTracker] stopTracking];
    [[ZTInteractionTracker sharedTracker] stopTracking];
    
    // Invalidate timer
    [instance.flushTimer invalidate];
    instance.flushTimer = nil;
    
    instance.running = NO;
}

+ (BOOL)isRunning {
    return [ZTAnalytics sharedInstance].running;
}

+ (ZTAnalyticsConfiguration *)configuration {
    return [ZTAnalytics sharedInstance].config;
}

+ (void)trackScreen:(NSString *)screenName {
    [self trackScreen:screenName metadata:nil];
}

+ (void)trackScreen:(NSString *)screenName metadata:(NSDictionary *)metadata {
    [[ZTScreenTracker sharedTracker] trackScreenView:screenName metadata:metadata];
}

+ (void)trackEvent:(NSString *)eventName properties:(NSDictionary *)properties {
    NSMutableDictionary *event = [NSMutableDictionary dictionary];
    event[@"event_name"] = eventName;
    event[@"timestamp"] = @([[NSDate date] timeIntervalSince1970]);
    
    if (properties) {
        event[@"properties"] = properties;
    }
    
    // Add user context
    ZTAnalytics *instance = [ZTAnalytics sharedInstance];
    if (instance.userId) {
        event[@"user_id"] = instance.userId;
    }
    
    if (instance.userProperties.count > 0) {
        event[@"user_properties"] = instance.userProperties;
    }
    
    // Post notification for event queue
    [[NSNotificationCenter defaultCenter] postNotificationName:@"ZTCustomEvent"
                                                        object:nil
                                                      userInfo:event];
}

+ (void)setUserId:(NSString *)userId {
    [ZTAnalytics sharedInstance].userId = userId;
    NSLog(@"[ZTAnalytics] User ID set: %@", userId);
}

+ (void)setUserProperties:(NSDictionary *)properties {
    ZTAnalytics *instance = [ZTAnalytics sharedInstance];
    [instance.userProperties addEntriesFromDictionary:properties];
    NSLog(@"[ZTAnalytics] User properties updated");
}

+ (void)flush {
    NSLog(@"[ZTAnalytics] Flushing events");
    
    // Post notification for event queue to flush
    [[NSNotificationCenter defaultCenter] postNotificationName:@"ZTFlushEvents"
                                                        object:nil];
}

+ (NSString *)version {
    return ZT_ANALYTICS_VERSION;
}

#pragma mark - App Lifecycle

- (void)applicationDidBecomeActive:(NSNotification *)notification {
    if (self.running) {
        [ZTAnalytics trackEvent:@"app_foreground" properties:nil];
    }
}

- (void)applicationWillResignActive:(NSNotification *)notification {
    if (self.running) {
        [ZTAnalytics trackEvent:@"app_background" properties:nil];
        [ZTAnalytics flush];
    }
}

- (void)applicationWillTerminate:(NSNotification *)notification {
    if (self.running) {
        [ZTAnalytics trackEvent:@"app_terminate" properties:nil];
        [ZTAnalytics flush];
    }
}

#pragma mark - Timer

- (void)flushTimerFired:(NSTimer *)timer {
    [ZTAnalytics flush];
}

@end

#pragma mark - Auto-initialization

/**
 * Automatic SDK initialization via +load method.
 *
 * This is called when the dylib is loaded, before main() executes.
 * Enables zero-configuration analytics for injected binaries.
 */
@interface ZTAnalyticsAutoInit : NSObject
@end

@implementation ZTAnalyticsAutoInit

+ (void)load {
    // Auto-initialize with default configuration
    // Can be overridden by calling startWithConfiguration: explicitly
    
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(1.0 * NSEC_PER_SEC)), dispatch_get_main_queue(), ^{
        if (![ZTAnalytics isRunning]) {
            NSLog(@"[ZTAnalytics] Auto-initializing with default configuration");
            
            // Check for MDM configuration
            NSDictionary *mdmConfig = [self loadMDMConfiguration];
            
            ZTAnalyticsConfiguration *config = [ZTAnalyticsConfiguration defaultConfiguration];
            
            if (mdmConfig[@"api_endpoint"]) {
                config.apiEndpoint = mdmConfig[@"api_endpoint"];
            }
            
            if (mdmConfig[@"api_key"]) {
                config.apiKey = mdmConfig[@"api_key"];
            }
            
            [ZTAnalytics startWithConfiguration:config];
        }
    });
}

+ (NSDictionary *)loadMDMConfiguration {
    // Load configuration from UserDefaults (set by MDM)
    NSUserDefaults *defaults = [NSUserDefaults standardUserDefaults];
    NSDictionary *config = [defaults dictionaryForKey:@"com.ztanalytics.config"];
    return config ?: @{};
}

@end
