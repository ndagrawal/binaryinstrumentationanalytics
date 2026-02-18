//
//  ZTSwizzleEngine.h
//  ZTAnalytics
//
//  Zero-Tagging Analytics - Method Swizzling Engine
//  Performs runtime method interception with hook chaining support
//

#import <Foundation/Foundation.h>
#import <objc/runtime.h>

NS_ASSUME_NONNULL_BEGIN

/**
 * Swizzle completion block type
 *
 * @param originalIMP Original implementation pointer
 * @param swizzledIMP Swizzled implementation pointer
 */
typedef void (^ZTSwizzleCompletionBlock)(IMP originalIMP, IMP swizzledIMP);

/**
 * Method swizzling engine with hook chaining support.
 *
 * Provides safe method swizzling that preserves existing swizzles
 * from other SDKs (Firebase, Sentry, etc.) through hook chaining.
 *
 * Thread-safe and compatible with iOS 16+/17+ security features:
 * - PAC (Pointer Authentication Codes)
 * - PPL (Page Protection Layer)
 * - SSV (Signed System Volume)
 */
@interface ZTSwizzleEngine : NSObject

/**
 * Shared swizzle engine instance
 */
+ (instancetype)sharedEngine;

/**
 * Swizzle instance method with hook chaining
 *
 * @param originalClass Class containing the method to swizzle
 * @param originalSelector Selector to swizzle
 * @param swizzledClass Class containing the replacement method
 * @param swizzledSelector Replacement selector
 * @param completion Optional completion block called after swizzling
 * @return YES if successful, NO otherwise
 */
- (BOOL)swizzleInstanceMethod:(Class)originalClass
             originalSelector:(SEL)originalSelector
               swizzledClass:(Class)swizzledClass
             swizzledSelector:(SEL)swizzledSelector
                   completion:(nullable ZTSwizzleCompletionBlock)completion;

/**
 * Swizzle class method with hook chaining
 *
 * @param originalClass Class containing the class method to swizzle
 * @param originalSelector Selector to swizzle
 * @param swizzledClass Class containing the replacement method
 * @param swizzledSelector Replacement selector
 * @param completion Optional completion block called after swizzling
 * @return YES if successful, NO otherwise
 */
- (BOOL)swizzleClassMethod:(Class)originalClass
          originalSelector:(SEL)originalSelector
            swizzledClass:(Class)swizzledClass
          swizzledSelector:(SEL)swizzledSelector
                completion:(nullable ZTSwizzleCompletionBlock)completion;

/**
 * Check if a method has been swizzled
 *
 * @param class Class to check
 * @param selector Selector to check
 * @return YES if method has been swizzled by this engine
 */
- (BOOL)isMethodSwizzled:(Class)class selector:(SEL)selector;

/**
 * Get original implementation for swizzled method
 *
 * @param class Class containing the method
 * @param selector Swizzled selector
 * @return Original IMP, or NULL if not swizzled
 */
- (nullable IMP)originalImplementation:(Class)class selector:(SEL)selector;

/**
 * Reset all swizzles (for testing only)
 */
- (void)resetAllSwizzles;

@end

/**
 * Convenience macro for swizzling instance methods in the same class
 */
#define ZT_SWIZZLE_INSTANCE_METHOD(class, original, swizzled) \
    [[ZTSwizzleEngine sharedEngine] swizzleInstanceMethod:class \
                                         originalSelector:@selector(original) \
                                           swizzledClass:class \
                                         swizzledSelector:@selector(swizzled) \
                                               completion:nil]

/**
 * Convenience macro for swizzling class methods
 */
#define ZT_SWIZZLE_CLASS_METHOD(class, original, swizzled) \
    [[ZTSwizzleEngine sharedEngine] swizzleClassMethod:class \
                                      originalSelector:@selector(original) \
                                        swizzledClass:class \
                                      swizzledSelector:@selector(swizzled) \
                                            completion:nil]

NS_ASSUME_NONNULL_END
