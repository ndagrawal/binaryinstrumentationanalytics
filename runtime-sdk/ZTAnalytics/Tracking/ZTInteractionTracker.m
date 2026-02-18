//
//  ZTInteractionTracker.m
//  ZTAnalytics
//
//  Automatic interaction tracking implementation
//

#import "ZTInteractionTracker.h"
#import "ZTScreenTracker.h"
#import "../Core/ZTSwizzleEngine.h"

#pragma mark - Interaction Event

@implementation ZTInteractionEvent

- (NSDictionary *)toDictionary {
    NSMutableDictionary *dict = [NSMutableDictionary dictionary];
    dict[@"type"] = [self interactionTypeString:self.type];
    dict[@"element_id"] = self.elementId ?: @"";
    dict[@"element_class"] = self.elementClass ?: @"";
    dict[@"timestamp"] = @([self.timestamp timeIntervalSince1970]);
    
    if (self.elementLabel) {
        dict[@"element_label"] = self.elementLabel;
    }
    
    if (self.screenName) {
        dict[@"screen_name"] = self.screenName;
    }
    
    if (self.metadata) {
        dict[@"metadata"] = self.metadata;
    }
    
    return dict;
}

- (NSString *)interactionTypeString:(ZTInteractionType)type {
    switch (type) {
        case ZTInteractionTypeTap: return @"tap";
        case ZTInteractionTypeSwipe: return @"swipe";
        case ZTInteractionTypeLongPress: return @"long_press";
        case ZTInteractionTypeTextInput: return @"text_input";
        case ZTInteractionTypeButtonTap: return @"button_tap";
        case ZTInteractionTypeSegmentChange: return @"segment_change";
        case ZTInteractionTypeSwitchToggle: return @"switch_toggle";
        case ZTInteractionTypeSliderChange: return @"slider_change";
        default: return @"other";
    }
}

@end

#pragma mark - Interaction Tracker

@interface ZTInteractionTracker ()

@property (nonatomic, assign) BOOL isTracking;
@property (nonatomic, strong) NSMutableArray<ZTInteractionEvent *> *interactionHistory;
@property (nonatomic, strong) NSLock *lock;

@end

@implementation ZTInteractionTracker

#pragma mark - Singleton

+ (instancetype)sharedTracker {
    static ZTInteractionTracker *sharedInstance = nil;
    static dispatch_once_t onceToken;
    dispatch_once(&onceToken, ^{
        sharedInstance = [[self alloc] init];
    });
    return sharedInstance;
}

- (instancetype)init {
    self = [super init];
    if (self) {
        _interactionHistory = [NSMutableArray array];
        _lock = [[NSLock alloc] init];
        _isTracking = NO;
    }
    return self;
}

#pragma mark - Public Methods

- (void)startTracking {
    if (self.isTracking) {
        NSLog(@"[ZTInteractionTracker] Already tracking");
        return;
    }
    
    NSLog(@"[ZTInteractionTracker] Starting automatic interaction tracking");
    
    // Swizzle UIControl sendAction:to:forEvent:
    [self swizzleControlMethods];
    
    // Swizzle UIGestureRecognizer
    [self swizzleGestureRecognizerMethods];
    
    // Swizzle UITextField/UITextView for text input
    [self swizzleTextInputMethods];
    
    self.isTracking = YES;
}

- (void)stopTracking {
    if (!self.isTracking) {
        return;
    }
    
    NSLog(@"[ZTInteractionTracker] Stopping interaction tracking");
    self.isTracking = NO;
}

- (NSArray<ZTInteractionEvent *> *)interactionHistory:(NSUInteger)limit {
    [self.lock lock];
    NSUInteger count = MIN(limit, self.interactionHistory.count);
    NSArray *recent = [self.interactionHistory subarrayWithRange:
                      NSMakeRange(self.interactionHistory.count - count, count)];
    [self.lock unlock];
    return recent;
}

- (void)trackInteraction:(ZTInteractionType)type
               elementId:(NSString *)elementId
                metadata:(NSDictionary *)metadata {
    
    [self recordInteraction:type
                  elementId:elementId
               elementClass:@"Manual"
               elementLabel:nil
                   metadata:metadata];
}

#pragma mark - Swizzling

- (void)swizzleControlMethods {
    ZTSwizzleEngine *engine = [ZTSwizzleEngine sharedEngine];
    
    // Swizzle UIControl sendAction:to:forEvent:
    [engine swizzleInstanceMethod:[UIControl class]
                 originalSelector:@selector(sendAction:to:forEvent:)
                   swizzledClass:[self class]
                 swizzledSelector:@selector(zt_sendAction:to:forEvent:)
                       completion:nil];
}

- (void)swizzleGestureRecognizerMethods {
    ZTSwizzleEngine *engine = [ZTSwizzleEngine sharedEngine];
    
    // Swizzle UIGestureRecognizer setState:
    [engine swizzleInstanceMethod:[UIGestureRecognizer class]
                 originalSelector:@selector(setState:)
                   swizzledClass:[self class]
                 swizzledSelector:@selector(zt_setState:)
                       completion:nil];
}

- (void)swizzleTextInputMethods {
    ZTSwizzleEngine *engine = [ZTSwizzleEngine sharedEngine];
    
    // Swizzle UITextField textDidChange
    // Note: This is a simplified version - production would use delegate methods
}

#pragma mark - Swizzled Methods

- (void)zt_sendAction:(SEL)action to:(id)target forEvent:(UIEvent *)event {
    // Call original implementation
    [self zt_sendAction:action to:target forEvent:event];
    
    // Track interaction
    if ([self isKindOfClass:[UIControl class]]) {
        UIControl *control = (UIControl *)self;
        
        ZTInteractionType type = [ZTInteractionTracker interactionTypeForControl:control];
        NSString *elementId = [ZTInteractionTracker elementIdForControl:control];
        NSString *elementClass = NSStringFromClass([control class]);
        NSString *elementLabel = [ZTInteractionTracker elementLabelForControl:control];
        
        [[ZTInteractionTracker sharedTracker] recordInteraction:type
                                                      elementId:elementId
                                                   elementClass:elementClass
                                                   elementLabel:elementLabel
                                                       metadata:nil];
    }
}

- (void)zt_setState:(UIGestureRecognizerState)state {
    // Call original implementation
    [self zt_setState:state];
    
    // Track gesture when it ends
    if (state == UIGestureRecognizerStateEnded) {
        if ([self isKindOfClass:[UIGestureRecognizer class]]) {
            UIGestureRecognizer *gesture = (UIGestureRecognizer *)self;
            
            ZTInteractionType type = [ZTInteractionTracker interactionTypeForGesture:gesture];
            NSString *elementId = [ZTInteractionTracker elementIdForView:gesture.view];
            NSString *elementClass = NSStringFromClass([gesture.view class]);
            
            [[ZTInteractionTracker sharedTracker] recordInteraction:type
                                                          elementId:elementId
                                                       elementClass:elementClass
                                                       elementLabel:nil
                                                           metadata:nil];
        }
    }
}

#pragma mark - Interaction Recording

- (void)recordInteraction:(ZTInteractionType)type
                elementId:(NSString *)elementId
             elementClass:(NSString *)elementClass
             elementLabel:(NSString *)elementLabel
                 metadata:(NSDictionary *)metadata {
    
    [self.lock lock];
    
    // Create interaction event
    ZTInteractionEvent *event = [[ZTInteractionEvent alloc] init];
    event.type = type;
    event.elementId = elementId;
    event.elementClass = elementClass;
    event.elementLabel = elementLabel;
    event.screenName = [[ZTScreenTracker sharedTracker] currentScreenName];
    event.timestamp = [NSDate date];
    event.metadata = metadata;
    
    // Add to history
    [self.interactionHistory addObject:event];
    
    // Limit history size
    if (self.interactionHistory.count > 200) {
        [self.interactionHistory removeObjectAtIndex:0];
    }
    
    [self.lock unlock];
    
    NSLog(@"[ZTInteractionTracker] Interaction: %@ on %@", 
          [event interactionTypeString:type], elementId);
    
    // Post notification for event queue
    [[NSNotificationCenter defaultCenter] postNotificationName:@"ZTInteractionEvent" 
                                                        object:nil 
                                                      userInfo:[event toDictionary]];
}

#pragma mark - Utilities

+ (ZTInteractionType)interactionTypeForControl:(UIControl *)control {
    if ([control isKindOfClass:[UIButton class]]) {
        return ZTInteractionTypeButtonTap;
    } else if ([control isKindOfClass:[UISwitch class]]) {
        return ZTInteractionTypeSwitchToggle;
    } else if ([control isKindOfClass:[UISlider class]]) {
        return ZTInteractionTypeSliderChange;
    } else if ([control isKindOfClass:[UISegmentedControl class]]) {
        return ZTInteractionTypeSegmentChange;
    }
    return ZTInteractionTypeTap;
}

+ (ZTInteractionType)interactionTypeForGesture:(UIGestureRecognizer *)gesture {
    if ([gesture isKindOfClass:[UITapGestureRecognizer class]]) {
        return ZTInteractionTypeTap;
    } else if ([gesture isKindOfClass:[UISwipeGestureRecognizer class]]) {
        return ZTInteractionTypeSwipe;
    } else if ([gesture isKindOfClass:[UILongPressGestureRecognizer class]]) {
        return ZTInteractionTypeLongPress;
    }
    return ZTInteractionTypeOther;
}

+ (NSString *)elementIdForControl:(UIControl *)control {
    // Try to get a meaningful identifier
    
    // 1. Check accessibility identifier
    if (control.accessibilityIdentifier && control.accessibilityIdentifier.length > 0) {
        return control.accessibilityIdentifier;
    }
    
    // 2. Check tag
    if (control.tag != 0) {
        return [NSString stringWithFormat:@"tag_%ld", (long)control.tag];
    }
    
    // 3. Use memory address as fallback
    return [NSString stringWithFormat:@"%@_%p", NSStringFromClass([control class]), control];
}

+ (NSString *)elementIdForView:(UIView *)view {
    if (!view) {
        return @"unknown";
    }
    
    if (view.accessibilityIdentifier && view.accessibilityIdentifier.length > 0) {
        return view.accessibilityIdentifier;
    }
    
    if (view.tag != 0) {
        return [NSString stringWithFormat:@"tag_%ld", (long)view.tag];
    }
    
    return [NSString stringWithFormat:@"%@_%p", NSStringFromClass([view class]), view];
}

+ (NSString *)elementLabelForControl:(UIControl *)control {
    // Try to get a human-readable label
    
    // 1. Check accessibility label
    if (control.accessibilityLabel && control.accessibilityLabel.length > 0) {
        return control.accessibilityLabel;
    }
    
    // 2. For UIButton, get title
    if ([control isKindOfClass:[UIButton class]]) {
        UIButton *button = (UIButton *)control;
        NSString *title = [button titleForState:UIControlStateNormal];
        if (title && title.length > 0) {
            return title;
        }
    }
    
    // 3. For UISegmentedControl, get selected title
    if ([control isKindOfClass:[UISegmentedControl class]]) {
        UISegmentedControl *segment = (UISegmentedControl *)control;
        if (segment.selectedSegmentIndex != UISegmentedControlNoSegment) {
            NSString *title = [segment titleForSegmentAtIndex:segment.selectedSegmentIndex];
            if (title) {
                return title;
            }
        }
    }
    
    return nil;
}

@end
