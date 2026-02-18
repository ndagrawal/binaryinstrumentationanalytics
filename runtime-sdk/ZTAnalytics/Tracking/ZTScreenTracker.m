//
//  ZTScreenTracker.m
//  ZTAnalytics
//
//  Automatic screen tracking implementation
//

#import "ZTScreenTracker.h"
#import "../Core/ZTSwizzleEngine.h"

#pragma mark - Screen Event

@implementation ZTScreenEvent

- (NSDictionary *)toDictionary {
    NSMutableDictionary *dict = [NSMutableDictionary dictionary];
    dict[@"screen_name"] = self.screenName ?: @"";
    dict[@"screen_class"] = self.screenClass ?: @"";
    dict[@"timestamp"] = @([self.timestamp timeIntervalSince1970]);
    dict[@"duration"] = @(self.duration);
    
    if (self.previousScreen) {
        dict[@"previous_screen"] = self.previousScreen;
    }
    
    if (self.metadata) {
        dict[@"metadata"] = self.metadata;
    }
    
    return dict;
}

@end

#pragma mark - Screen Tracker

@interface ZTScreenTracker ()

@property (nonatomic, assign) BOOL isTracking;
@property (nonatomic, strong) NSMutableArray<ZTScreenEvent *> *screenHistory;
@property (nonatomic, strong) NSMutableDictionary<NSString *, NSDate *> *screenStartTimes;
@property (nonatomic, copy, nullable) NSString *currentScreen;
@property (nonatomic, strong) NSLock *lock;

@end

@implementation ZTScreenTracker

#pragma mark - Singleton

+ (instancetype)sharedTracker {
    static ZTScreenTracker *sharedInstance = nil;
    static dispatch_once_t onceToken;
    dispatch_once(&onceToken, ^{
        sharedInstance = [[self alloc] init];
    });
    return sharedInstance;
}

- (instancetype)init {
    self = [super init];
    if (self) {
        _screenHistory = [NSMutableArray array];
        _screenStartTimes = [NSMutableDictionary dictionary];
        _lock = [[NSLock alloc] init];
        _isTracking = NO;
    }
    return self;
}

#pragma mark - Public Methods

- (void)startTracking {
    if (self.isTracking) {
        NSLog(@"[ZTScreenTracker] Already tracking");
        return;
    }
    
    NSLog(@"[ZTScreenTracker] Starting automatic screen tracking");
    
    // Swizzle UIViewController lifecycle methods
    [self swizzleViewControllerMethods];
    
    // Swizzle UINavigationController methods
    [self swizzleNavigationControllerMethods];
    
    // Swizzle UITabBarController methods
    [self swizzleTabBarControllerMethods];
    
    self.isTracking = YES;
}

- (void)stopTracking {
    if (!self.isTracking) {
        return;
    }
    
    NSLog(@"[ZTScreenTracker] Stopping screen tracking");
    self.isTracking = NO;
}

- (NSString *)currentScreenName {
    [self.lock lock];
    NSString *name = self.currentScreen;
    [self.lock unlock];
    return name;
}

- (NSArray<NSString *> *)screenHistory:(NSUInteger)limit {
    [self.lock lock];
    NSUInteger count = MIN(limit, self.screenHistory.count);
    NSArray *recent = [self.screenHistory subarrayWithRange:NSMakeRange(self.screenHistory.count - count, count)];
    NSArray<NSString *> *names = [recent valueForKey:@"screenName"];
    [self.lock unlock];
    return names;
}

- (void)trackScreenView:(NSString *)screenName metadata:(NSDictionary *)metadata {
    [self recordScreenView:screenName 
                screenClass:@"Manual" 
                   metadata:metadata];
}

#pragma mark - Swizzling

- (void)swizzleViewControllerMethods {
    ZTSwizzleEngine *engine = [ZTSwizzleEngine sharedEngine];
    
    // Swizzle viewDidAppear:
    [engine swizzleInstanceMethod:[UIViewController class]
                 originalSelector:@selector(viewDidAppear:)
                   swizzledClass:[self class]
                 swizzledSelector:@selector(zt_viewDidAppear:)
                       completion:nil];
    
    // Swizzle viewDidDisappear:
    [engine swizzleInstanceMethod:[UIViewController class]
                 originalSelector:@selector(viewDidDisappear:)
                   swizzledClass:[self class]
                 swizzledSelector:@selector(zt_viewDidDisappear:)
                       completion:nil];
}

- (void)swizzleNavigationControllerMethods {
    ZTSwizzleEngine *engine = [ZTSwizzleEngine sharedEngine];
    
    // Swizzle pushViewController:animated:
    [engine swizzleInstanceMethod:[UINavigationController class]
                 originalSelector:@selector(pushViewController:animated:)
                   swizzledClass:[self class]
                 swizzledSelector:@selector(zt_pushViewController:animated:)
                       completion:nil];
    
    // Swizzle popViewControllerAnimated:
    [engine swizzleInstanceMethod:[UINavigationController class]
                 originalSelector:@selector(popViewControllerAnimated:)
                   swizzledClass:[self class]
                 swizzledSelector:@selector(zt_popViewControllerAnimated:)
                       completion:nil];
}

- (void)swizzleTabBarControllerMethods {
    ZTSwizzleEngine *engine = [ZTSwizzleEngine sharedEngine];
    
    // Swizzle setSelectedIndex:
    [engine swizzleInstanceMethod:[UITabBarController class]
                 originalSelector:@selector(setSelectedIndex:)
                   swizzledClass:[self class]
                 swizzledSelector:@selector(zt_setSelectedIndex:)
                       completion:nil];
}

#pragma mark - Swizzled Methods

- (void)zt_viewDidAppear:(BOOL)animated {
    // Call original implementation
    [self zt_viewDidAppear:animated];  // This calls the original due to method exchange
    
    // Track screen view
    if ([self isKindOfClass:[UIViewController class]]) {
        UIViewController *vc = (UIViewController *)self;
        NSString *screenName = [ZTScreenTracker screenNameForViewController:vc];
        NSString *screenClass = NSStringFromClass([vc class]);
        
        [[ZTScreenTracker sharedTracker] recordScreenView:screenName 
                                              screenClass:screenClass 
                                                 metadata:nil];
    }
}

- (void)zt_viewDidDisappear:(BOOL)animated {
    // Call original implementation
    [self zt_viewDidDisappear:animated];
    
    // Record screen disappearance
    if ([self isKindOfClass:[UIViewController class]]) {
        UIViewController *vc = (UIViewController *)self;
        NSString *screenName = [ZTScreenTracker screenNameForViewController:vc];
        
        [[ZTScreenTracker sharedTracker] recordScreenDisappear:screenName];
    }
}

- (void)zt_pushViewController:(UIViewController *)viewController animated:(BOOL)animated {
    // Call original implementation
    [self zt_pushViewController:viewController animated:animated];
    
    // Navigation event will be captured by viewDidAppear:
}

- (UIViewController *)zt_popViewControllerAnimated:(BOOL)animated {
    UIViewController *vc = [self zt_popViewControllerAnimated:animated];
    
    // Pop event will be captured by viewDidAppear:/viewDidDisappear:
    
    return vc;
}

- (void)zt_setSelectedIndex:(NSUInteger)selectedIndex {
    // Call original implementation
    [self zt_setSelectedIndex:selectedIndex];
    
    // Tab change will be captured by viewDidAppear:
}

#pragma mark - Screen Recording

- (void)recordScreenView:(NSString *)screenName 
             screenClass:(NSString *)screenClass 
                metadata:(NSDictionary *)metadata {
    
    [self.lock lock];
    
    NSString *previousScreen = self.currentScreen;
    self.currentScreen = screenName;
    
    // Create screen event
    ZTScreenEvent *event = [[ZTScreenEvent alloc] init];
    event.screenName = screenName;
    event.screenClass = screenClass;
    event.previousScreen = previousScreen;
    event.timestamp = [NSDate date];
    event.metadata = metadata;
    
    // Record start time
    self.screenStartTimes[screenName] = event.timestamp;
    
    // Add to history
    [self.screenHistory addObject:event];
    
    // Limit history size
    if (self.screenHistory.count > 100) {
        [self.screenHistory removeObjectAtIndex:0];
    }
    
    [self.lock unlock];
    
    NSLog(@"[ZTScreenTracker] Screen view: %@ (%@)", screenName, screenClass);
    
    // Post notification for event queue
    [[NSNotificationCenter defaultCenter] postNotificationName:@"ZTScreenViewEvent" 
                                                        object:nil 
                                                      userInfo:[event toDictionary]];
}

- (void)recordScreenDisappear:(NSString *)screenName {
    [self.lock lock];
    
    NSDate *startTime = self.screenStartTimes[screenName];
    if (startTime) {
        NSTimeInterval duration = [[NSDate date] timeIntervalSinceDate:startTime];
        
        // Find the corresponding event and update duration
        for (ZTScreenEvent *event in [self.screenHistory reverseObjectEnumerator]) {
            if ([event.screenName isEqualToString:screenName]) {
                event.duration = duration;
                break;
            }
        }
        
        [self.screenStartTimes removeObjectForKey:screenName];
        
        NSLog(@"[ZTScreenTracker] Screen disappear: %@ (duration: %.2fs)", screenName, duration);
    }
    
    [self.lock unlock];
}

#pragma mark - Utilities

+ (NSString *)screenNameForViewController:(UIViewController *)viewController {
    // Try to get a meaningful screen name
    
    // 1. Check if view controller has a title
    if (viewController.title && viewController.title.length > 0) {
        return viewController.title;
    }
    
    // 2. Check navigation item title
    if (viewController.navigationItem.title && viewController.navigationItem.title.length > 0) {
        return viewController.navigationItem.title;
    }
    
    // 3. Use class name
    NSString *className = NSStringFromClass([viewController class]);
    
    // Remove common suffixes
    className = [className stringByReplacingOccurrencesOfString:@"ViewController" withString:@""];
    className = [className stringByReplacingOccurrencesOfString:@"Controller" withString:@""];
    
    // Remove module prefix (Swift classes)
    NSArray *components = [className componentsSeparatedByString:@"."];
    if (components.count > 1) {
        className = [components lastObject];
    }
    
    return className;
}

@end
