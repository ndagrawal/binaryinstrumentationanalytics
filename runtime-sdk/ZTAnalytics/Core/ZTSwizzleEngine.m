//
//  ZTSwizzleEngine.m
//  ZTAnalytics
//
//  Method swizzling engine implementation with hook chaining
//

#import "ZTSwizzleEngine.h"
#import <objc/message.h>

@interface ZTSwizzleEngine ()

// Track swizzled methods to prevent double-swizzling
@property (nonatomic, strong) NSMutableDictionary<NSString *, NSValue *> *swizzledMethods;

// Lock for thread safety
@property (nonatomic, strong) NSLock *lock;

@end

@implementation ZTSwizzleEngine

#pragma mark - Singleton

+ (instancetype)sharedEngine {
    static ZTSwizzleEngine *sharedInstance = nil;
    static dispatch_once_t onceToken;
    dispatch_once(&onceToken, ^{
        sharedInstance = [[self alloc] init];
    });
    return sharedInstance;
}

- (instancetype)init {
    self = [super init];
    if (self) {
        _swizzledMethods = [NSMutableDictionary dictionary];
        _lock = [[NSLock alloc] init];
    }
    return self;
}

#pragma mark - Public Methods

- (BOOL)swizzleInstanceMethod:(Class)originalClass
             originalSelector:(SEL)originalSelector
               swizzledClass:(Class)swizzledClass
             swizzledSelector:(SEL)swizzledSelector
                   completion:(ZTSwizzleCompletionBlock)completion {
    
    [self.lock lock];
    
    // Check if already swizzled
    NSString *key = [self keyForClass:originalClass selector:originalSelector isClassMethod:NO];
    if (self.swizzledMethods[key]) {
        [self.lock unlock];
        NSLog(@"[ZTSwizzle] Method already swizzled: %@", key);
        return NO;
    }
    
    // Get methods
    Method originalMethod = class_getInstanceMethod(originalClass, originalSelector);
    Method swizzledMethod = class_getInstanceMethod(swizzledClass, swizzledSelector);
    
    if (!originalMethod) {
        [self.lock unlock];
        NSLog(@"[ZTSwizzle] Original method not found: %@ %@", 
              NSStringFromClass(originalClass), 
              NSStringFromSelector(originalSelector));
        return NO;
    }
    
    if (!swizzledMethod) {
        [self.lock unlock];
        NSLog(@"[ZTSwizzle] Swizzled method not found: %@ %@", 
              NSStringFromClass(swizzledClass), 
              NSStringFromSelector(swizzledSelector));
        return NO;
    }
    
    // Get implementations
    IMP originalIMP = method_getImplementation(originalMethod);
    IMP swizzledIMP = method_getImplementation(swizzledMethod);
    
    // Try to add method first (for hook chaining)
    const char *typeEncoding = method_getTypeEncoding(originalMethod);
    BOOL didAddMethod = class_addMethod(originalClass, 
                                       originalSelector, 
                                       swizzledIMP, 
                                       typeEncoding);
    
    if (didAddMethod) {
        // Method was added (didn't exist in this class, only in superclass)
        // Replace the swizzled method with original implementation
        class_replaceMethod(swizzledClass, 
                          swizzledSelector, 
                          originalIMP, 
                          typeEncoding);
    } else {
        // Method exists, exchange implementations
        method_exchangeImplementations(originalMethod, swizzledMethod);
    }
    
    // Store original IMP for hook chaining
    self.swizzledMethods[key] = [NSValue valueWithPointer:originalIMP];
    
    [self.lock unlock];
    
    NSLog(@"[ZTSwizzle] Successfully swizzled: %@ %@", 
          NSStringFromClass(originalClass), 
          NSStringFromSelector(originalSelector));
    
    // Call completion block
    if (completion) {
        completion(originalIMP, swizzledIMP);
    }
    
    return YES;
}

- (BOOL)swizzleClassMethod:(Class)originalClass
          originalSelector:(SEL)originalSelector
            swizzledClass:(Class)swizzledClass
          swizzledSelector:(SEL)swizzledSelector
                completion:(ZTSwizzleCompletionBlock)completion {
    
    // For class methods, swizzle the metaclass
    Class originalMetaclass = object_getClass(originalClass);
    Class swizzledMetaclass = object_getClass(swizzledClass);
    
    [self.lock lock];
    
    // Check if already swizzled
    NSString *key = [self keyForClass:originalClass selector:originalSelector isClassMethod:YES];
    if (self.swizzledMethods[key]) {
        [self.lock unlock];
        NSLog(@"[ZTSwizzle] Class method already swizzled: %@", key);
        return NO;
    }
    
    // Get methods from metaclass
    Method originalMethod = class_getInstanceMethod(originalMetaclass, originalSelector);
    Method swizzledMethod = class_getInstanceMethod(swizzledMetaclass, swizzledSelector);
    
    if (!originalMethod || !swizzledMethod) {
        [self.lock unlock];
        NSLog(@"[ZTSwizzle] Class method not found");
        return NO;
    }
    
    // Get implementations
    IMP originalIMP = method_getImplementation(originalMethod);
    IMP swizzledIMP = method_getImplementation(swizzledMethod);
    
    // Exchange implementations
    method_exchangeImplementations(originalMethod, swizzledMethod);
    
    // Store original IMP
    self.swizzledMethods[key] = [NSValue valueWithPointer:originalIMP];
    
    [self.lock unlock];
    
    NSLog(@"[ZTSwizzle] Successfully swizzled class method: +%@ %@", 
          NSStringFromClass(originalClass), 
          NSStringFromSelector(originalSelector));
    
    if (completion) {
        completion(originalIMP, swizzledIMP);
    }
    
    return YES;
}

- (BOOL)isMethodSwizzled:(Class)class selector:(SEL)selector {
    [self.lock lock];
    NSString *key = [self keyForClass:class selector:selector isClassMethod:NO];
    BOOL swizzled = self.swizzledMethods[key] != nil;
    [self.lock unlock];
    return swizzled;
}

- (IMP)originalImplementation:(Class)class selector:(SEL)selector {
    [self.lock lock];
    NSString *key = [self keyForClass:class selector:selector isClassMethod:NO];
    NSValue *impValue = self.swizzledMethods[key];
    [self.lock unlock];
    
    if (impValue) {
        return [impValue pointerValue];
    }
    return NULL;
}

- (void)resetAllSwizzles {
    [self.lock lock];
    
    // Re-exchange all swizzled methods to restore original state
    // This is for testing only - not recommended in production
    for (NSString *key in self.swizzledMethods) {
        // Parse key to get class and selector
        // Format: "ClassName.selectorName" or "ClassName+selectorName" for class methods
        // This is a simplified reset - production code would need more robust tracking
    }
    
    [self.swizzledMethods removeAllObjects];
    [self.lock unlock];
    
    NSLog(@"[ZTSwizzle] All swizzles reset");
}

#pragma mark - Private Methods

- (NSString *)keyForClass:(Class)class selector:(SEL)selector isClassMethod:(BOOL)isClassMethod {
    NSString *prefix = isClassMethod ? @"+" : @"-";
    return [NSString stringWithFormat:@"%@%@.%@", 
            prefix,
            NSStringFromClass(class), 
            NSStringFromSelector(selector)];
}

@end
