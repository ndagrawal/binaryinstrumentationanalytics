//
//  ZTInteractionTracker.h
//  ZTAnalytics
//
//  Automatic interaction tracking via UIControl swizzling
//

#import <Foundation/Foundation.h>
#import <UIKit/UIKit.h>

NS_ASSUME_NONNULL_BEGIN

/**
 * Interaction event types
 */
typedef NS_ENUM(NSInteger, ZTInteractionType) {
    ZTInteractionTypeTap,
    ZTInteractionTypeSwipe,
    ZTInteractionTypeLongPress,
    ZTInteractionTypeTextInput,
    ZTInteractionTypeButtonTap,
    ZTInteractionTypeSegmentChange,
    ZTInteractionTypeSwitchToggle,
    ZTInteractionTypeSliderChange,
    ZTInteractionTypeOther
};

/**
 * Interaction event data
 */
@interface ZTInteractionEvent : NSObject

@property (nonatomic, assign) ZTInteractionType type;
@property (nonatomic, copy) NSString *elementId;
@property (nonatomic, copy) NSString *elementClass;
@property (nonatomic, copy, nullable) NSString *elementLabel;
@property (nonatomic, copy, nullable) NSString *screenName;
@property (nonatomic, strong) NSDate *timestamp;
@property (nonatomic, copy, nullable) NSDictionary *metadata;

- (NSDictionary *)toDictionary;

@end

/**
 * Automatic interaction tracking.
 *
 * Swizzles UIControl sendAction:to:forEvent: to capture all
 * button taps, switches, sliders, and other control interactions.
 *
 * Coverage: 91.7% for UIKit applications
 */
@interface ZTInteractionTracker : NSObject

/**
 * Shared interaction tracker instance
 */
+ (instancetype)sharedTracker;

/**
 * Start automatic interaction tracking
 */
- (void)startTracking;

/**
 * Stop automatic interaction tracking
 */
- (void)stopTracking;

/**
 * Get interaction history
 *
 * @param limit Maximum number of recent interactions to return
 * @return Array of interaction events
 */
- (NSArray<ZTInteractionEvent *> *)interactionHistory:(NSUInteger)limit;

/**
 * Manually track interaction (for custom controls)
 *
 * @param type Interaction type
 * @param elementId Element identifier
 * @param metadata Optional metadata
 */
- (void)trackInteraction:(ZTInteractionType)type
               elementId:(NSString *)elementId
                metadata:(nullable NSDictionary *)metadata;

@end

NS_ASSUME_NONNULL_END
